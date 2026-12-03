"""Invoice endpoints: upload, list, detail, document, audit, export, SSE stream."""
import asyncio
import json
import logging
import mimetypes
import os
import queue
import re
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.auth.deps import require_level
from app.config import settings
from app.database import SessionLocal, get_db, new_uuid
from app.models import AuditLog, Invoice, InvoiceStatus, User
from app.schemas import (
    AuditLogOut,
    BatchUploadItem,
    BatchUploadResponse,
    ExceptionResolveIn,
    ExceptionResolveOut,
    InvoiceDetail,
    InvoiceSummary,
    InvoiceUploadResponse,
)
from app.services.audit import record_audit
from app.services.audit_export import export_json, export_pdf
from app.services.events import bus
from app.services.ocr import OCRError, extract_document, render_document_page_png

router = APIRouter()
logger = logging.getLogger(__name__)

_ALLOWED = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
_EXT_TO_MIME = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
}
_MAX_BYTES_DETAIL = "File exceeds the 10 MB limit"
_UNSUPPORTED_MAGIC_DETAIL = (
    "Unsupported file type: expected PDF, PNG, JPEG, TIFF or WebP"
)
_MISSING_DOC_DETAIL = "The source document was not retained for this invoice"


def _sniff_media_type(header: bytes) -> str | None:
    """Identify supported document types from their leading magic bytes."""
    if header.startswith(b"%PDF"):
        return "application/pdf"
    if header.startswith(b"\x89PNG"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    return None


def _sanitise_filename(raw_name: str | None) -> str:
    """Keep the basename, replace disallowed characters, and forbid '..'."""
    base = (raw_name or "").replace("\\", "/").split("/")[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    while ".." in cleaned:
        cleaned = cleaned.replace("..", ".")
    if cleaned in {"", "."}:
        return "upload.pdf"
    if cleaned.startswith("."):
        cleaned = f"upload{cleaned}"
    return cleaned


def _check_content_length(request: Request) -> None:
    """Reject obviously oversized single-file uploads before buffering the body."""
    raw = request.headers.get("content-length")
    if raw is None:
        return
    try:
        length = int(raw)
    except ValueError:
        return
    # Allow multipart boundary/header overhead around an exact-limit upload.
    if length > settings.max_upload_bytes + 64 * 1024:
        raise HTTPException(status_code=413, detail=_MAX_BYTES_DETAIL)


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Enforce the upload size cap before reading where possible, and while reading."""
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(status_code=413, detail=_MAX_BYTES_DETAIL)
    part_cl = file.headers.get("content-length") if file.headers else None
    if part_cl is not None:
        try:
            if int(part_cl) > max_bytes:
                raise HTTPException(status_code=413, detail=_MAX_BYTES_DETAIL)
        except ValueError:
            pass

    chunks: list[bytes] = []
    total = 0
    chunk_size = min(max_bytes + 1, 1024 * 1024)
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail=_MAX_BYTES_DETAIL)
        chunks.append(chunk)
    return b"".join(chunks)


def _run_pipeline(
    invoice_id: str, file_path: str, raw_text: str, *, is_scanned_pdf: bool = False
) -> None:
    from app.agents.orchestrator import process_invoice

    db = SessionLocal()
    try:
        process_invoice(db, invoice_id, file_path, raw_text, is_scanned_pdf=is_scanned_pdf)
    except Exception as exc:  # noqa: BLE001
        try:
            invoice = db.get(Invoice, invoice_id)
            if invoice is not None:
                invoice.status = InvoiceStatus.ERROR.value
            record_audit(
                db,
                invoice_id=invoice_id,
                agent_name="orchestrator",
                action="pipeline_error",
                reasoning=f"Unhandled pipeline error: {exc}",
                confidence=0.0,
            )
            db.commit()
            bus.publish(
                invoice_id, {"type": "error", "status": "error", "message": str(exc)}
            )
        except Exception:  # noqa: BLE001
            pass
    finally:
        db.close()


async def _ingest(db: Session, file: UploadFile) -> tuple[Invoice, bool]:
    """Validate, OCR, retain and persist a pending Invoice row for one uploaded file.

    Raises HTTPException(400) for unsupported types, HTTPException(413) when over
    the upload cap, HTTPException(415) on magic-byte mismatch, and HTTPException(422)
    when the document is empty or has no extractable text. Persistence is committed
    here so the caller can queue the background pipeline against a real row id.
    """
    filename = file.filename or "upload.pdf"
    raw_base = filename.replace("\\", "/").split("/")[-1]
    suffix = os.path.splitext(raw_base)[1].lower() or ".pdf"
    if suffix not in _ALLOWED:
        raise HTTPException(
            status_code=400, detail=f"Unsupported file type: {suffix or 'unknown'}"
        )

    content = await _read_upload_bounded(file, settings.max_upload_bytes)
    if not content:
        raise HTTPException(status_code=422, detail=f"{filename}: uploaded file is empty")

    sniffed = _sniff_media_type(content[:16])
    expected = _EXT_TO_MIME.get(suffix)
    if sniffed is None or expected is None or sniffed != expected:
        raise HTTPException(status_code=415, detail=_UNSUPPORTED_MAGIC_DETAIL)

    safe_name = _sanitise_filename(raw_base)
    invoice_id = new_uuid()
    stored_path = safe_name
    retention_error: OSError | None = None

    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
        try:
            raw_text, is_scanned_pdf = extract_document(path)
        except OCRError as exc:
            raise HTTPException(status_code=422, detail=f"{filename}: {exc}")

        if not raw_text.strip():
            raise HTTPException(
                status_code=422, detail=f"{filename}: no text could be extracted"
            )

        upload_root = Path(settings.upload_dir).resolve()
        invoice_dir = (upload_root / invoice_id).resolve()
        dest_path = (invoice_dir / safe_name).resolve()
        if not dest_path.is_relative_to(invoice_dir):
            raise HTTPException(status_code=400, detail="Invalid filename")

        try:
            invoice_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest_path)
            stored_path = f"{invoice_id}/{safe_name}"
        except OSError as exc:
            retention_error = exc
            logger.warning(
                "Failed to retain uploaded document %s/%s: %s",
                invoice_id,
                safe_name,
                exc,
            )
            try:
                dest_path.unlink(missing_ok=True)
            except OSError:
                pass
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

    invoice = Invoice(
        id=invoice_id,
        invoice_number="",
        vendor_name="",
        amount=Decimal("0"),
        status=InvoiceStatus.PENDING.value,
        raw_text=raw_text,
        file_path=stored_path,
    )
    db.add(invoice)
    db.flush()
    if retention_error is not None:
        record_audit(
            db,
            invoice_id=invoice.id,
            agent_name="orchestrator",
            action="document_retention_error",
            reasoning=f"Failed to retain source document: {retention_error}",
            confidence=0.0,
        )
    db.commit()
    db.refresh(invoice)
    return invoice, is_scanned_pdf


@router.post(
    "/upload",
    response_model=InvoiceUploadResponse,
    status_code=201,
    dependencies=[Depends(require_level(1)), Depends(_check_content_length)],
)
async def upload_invoice(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> InvoiceUploadResponse:
    invoice, is_scanned_pdf = await _ingest(db, file)
    background_tasks.add_task(
        _run_pipeline,
        invoice.id,
        invoice.file_path or "",
        invoice.raw_text or "",
        is_scanned_pdf=is_scanned_pdf,
    )
    return InvoiceUploadResponse(invoice_id=invoice.id, status="pending")


@router.post(
    "/upload-batch",
    response_model=BatchUploadResponse,
    status_code=201,
    dependencies=[Depends(require_level(1))],
)
async def upload_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> BatchUploadResponse:
    """Upload many invoices at once. A bad file does not abort the batch: each result
    reports its own outcome so the UI can show partial success."""
    items: list[BatchUploadItem] = []
    for file in files:
        name = file.filename or "upload.pdf"
        try:
            invoice, is_scanned_pdf = await _ingest(db, file)
        except HTTPException as exc:
            items.append(
                BatchUploadItem(filename=name, status="failed", error=str(exc.detail))
            )
            continue
        background_tasks.add_task(
            _run_pipeline,
            invoice.id,
            invoice.file_path or "",
            invoice.raw_text or "",
            is_scanned_pdf=is_scanned_pdf,
        )
        items.append(
            BatchUploadItem(filename=name, invoice_id=invoice.id, status="pending")
        )
    accepted = sum(1 for item in items if item.invoice_id)
    return BatchUploadResponse(
        accepted=accepted, failed=len(items) - accepted, results=items
    )


# Alias without the trailing slash: dev reverse proxies normalise it away.
@router.get(
    "",
    response_model=list[InvoiceSummary],
    dependencies=[Depends(require_level(0))],
)
@router.get(
    "/",
    response_model=list[InvoiceSummary],
    dependencies=[Depends(require_level(0))],
)
def list_invoices(
    status: str | None = None,
    q: str | None = None,
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
) -> list[Invoice]:
    """List invoices newest-first, optionally filtered by status and a free-text query
    (invoice number, vendor, or PO number)."""
    stmt = select(Invoice).order_by(Invoice.created_at.desc())
    if status:
        stmt = stmt.where(Invoice.status == status)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Invoice.vendor_name).like(like),
                func.lower(Invoice.invoice_number).like(like),
                func.lower(func.coalesce(Invoice.po_number, "")).like(like),
            )
        )
    stmt = stmt.limit(min(max(limit, 1), 500)).offset(max(offset, 0))
    return list(db.execute(stmt).scalars())


@router.get(
    "/{invoice_id}",
    response_model=InvoiceDetail,
    dependencies=[Depends(require_level(0))],
)
def get_invoice(invoice_id: str, db: Session = Depends(get_db)) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice


def _resolve_retained_document(invoice_id: str, db: Session) -> Path:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if not invoice.file_path:
        raise HTTPException(status_code=404, detail=_MISSING_DOC_DETAIL)

    upload_root = Path(settings.upload_dir).resolve()
    candidate = (upload_root / invoice.file_path).resolve()
    if not candidate.is_relative_to(upload_root) or not candidate.is_file():
        raise HTTPException(status_code=404, detail=_MISSING_DOC_DETAIL)
    return candidate


@router.get(
    "/{invoice_id}/document",
    dependencies=[Depends(require_level(0))],
)
def get_invoice_document(
    invoice_id: str, db: Session = Depends(get_db)
) -> FileResponse:
    candidate = _resolve_retained_document(invoice_id, db)

    with open(candidate, "rb") as fh:
        header = fh.read(16)
    media_type = (
        _sniff_media_type(header)
        or mimetypes.guess_type(candidate.name)[0]
        or "application/octet-stream"
    )
    return FileResponse(
        path=candidate,
        media_type=media_type,
        filename=candidate.name,
        content_disposition_type="inline",
    )


@router.get(
    "/{invoice_id}/document/preview",
    dependencies=[Depends(require_level(0))],
)
def get_invoice_document_preview(
    invoice_id: str, page: int = 0, db: Session = Depends(get_db)
) -> Response:
    candidate = _resolve_retained_document(invoice_id, db)
    try:
        png_bytes, total_pages = render_document_page_png(str(candidate), page_index=page, dpi=160)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except OCRError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "X-Page-Count": str(total_pages),
            "Access-Control-Expose-Headers": "X-Page-Count",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get(
    "/{invoice_id}/audit",
    response_model=list[AuditLogOut],
    dependencies=[Depends(require_level(0))],
)
def get_audit(invoice_id: str, db: Session = Depends(get_db)) -> list[AuditLog]:
    if db.get(Invoice, invoice_id) is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.invoice_id == invoice_id)
            .order_by(AuditLog.created_at)
        ).scalars()
    )


@router.get(
    "/{invoice_id}/audit/export",
    dependencies=[Depends(require_level(0))],
)
def export_audit(
    invoice_id: str, format: str = "json", db: Session = Depends(get_db)
) -> Response:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    entries = list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.invoice_id == invoice_id)
            .order_by(AuditLog.created_at)
        ).scalars()
    )
    if format == "json":
        return Response(
            content=export_json(invoice, entries),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="audit-{invoice_id}.json"'},
        )
    if format == "pdf":
        return Response(
            content=export_pdf(invoice, entries),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="audit-{invoice_id}.pdf"'},
        )
    raise HTTPException(status_code=400, detail="format must be 'json' or 'pdf'")


@router.get(
    "/{invoice_id}/stream",
    dependencies=[Depends(require_level(0))],
)
async def stream_invoice(invoice_id: str) -> EventSourceResponse:
    async def event_stream():
        q = bus.subscribe(invoice_id)
        try:
            while True:
                try:
                    event = await asyncio.to_thread(q.get, timeout=300)
                except queue.Empty:
                    yield {"event": "timeout", "data": "{}"}
                    break
                yield {"event": "agent_event", "data": json.dumps(event, default=str)}
                if event.get("type") in ("invoice_completed", "error"):
                    break
        finally:
            bus.unsubscribe(invoice_id, q)

    return EventSourceResponse(event_stream())


@router.post(
    "/{invoice_id}/resolve-exception",
    response_model=ExceptionResolveOut,
)
def resolve_exception_endpoint(
    invoice_id: str,
    body: ExceptionResolveIn,
    user: User = Depends(require_level(1)),
    db: Session = Depends(get_db),
) -> ExceptionResolveOut:
    from app.api.approvals import resolve_invoice_exception

    return resolve_invoice_exception(invoice_id, body, user, db)
