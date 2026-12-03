"""Extraction agent — pulls structured invoice fields out of the raw text and
persists them to the Invoice row so validation/approval read consistent state.
"""
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Invoice, LineItem
from app.services import llm
from app.services.audit import record_audit
from app.services.events import bus
from app.services.ocr import OCRError, render_document_page_png

_SYSTEM = (
    "You are the Extraction Agent of an accounts-payable system. "
    "Extract structured invoice data from the document text. "
    "Return JSON only. Use null for any field not present."
)

_SCHEMA_HINT = """Return a JSON object with exactly these keys:
{
  "vendor_name": string,
  "vendor_email": string or null,
  "invoice_number": string,
  "amount": number,
  "currency": string (default "USD"),
  "tax_amount": number or null,
  "invoice_date": "YYYY-MM-DD" or null,
  "due_date": "YYYY-MM-DD" or null,
  "po_number": string or null,
  "line_items": [{"description": string, "quantity": number, "unit_price": number, "total": number}],
  "confidence": 0.0-1.0,
  "reasoning": string
}"""


def _dec(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("$", "").strip())
    except Exception:
        return None


def _date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception:
        return None


# --- Due-date recovery -------------------------------------------------------
# The model reads an explicit "Due:" line reliably but returns null when the due
# date is absent from the prompt's expected slot. These helpers only ever derive
# a date the document itself supports: an explicit due line, or payment terms
# ("Net 30") applied to the invoice date. A document that states neither yields
# null — the system does not invent a payment date.

_DUE_LABEL = r"(?:due(?:\s*date)?|payment\s+due|pay\s+by)"
_ISO = r"(\d{4}-\d{2}-\d{2})"
_DMY = r"(\d{1,2})/(\d{1,2})/(\d{4})"
_WORD_DATE = r"(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(\d{4})"

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _slash_date(a: int, b: int, y: int) -> date | None:
    """Resolve d/m/y vs m/d/y only when one reading is impossible.

    "02/06/2026" is genuinely ambiguous, so it resolves to nothing rather than
    guessing a payment date six months out.
    """
    if a > 12 and b <= 12:
        return _safe_date(y, b, a)
    if b > 12 and a <= 12:
        return _safe_date(y, a, b)
    return None


def _explicit_due_date(raw_text: str) -> date | None:
    text = raw_text or ""
    m = re.search(rf"{_DUE_LABEL}\s*[:\-—]?\s*{_ISO}", text, re.I)
    if m:
        return _safe_date(int(m.group(1)[:4]), int(m.group(1)[5:7]), int(m.group(1)[8:10]))
    m = re.search(rf"{_DUE_LABEL}\s*[:\-—]?\s*{_WORD_DATE}", text, re.I)
    if m:
        mon = _MONTHS.get(m.group(2)[:3].lower())
        if mon:
            return _safe_date(int(m.group(3)), mon, int(m.group(1)))
    m = re.search(rf"{_DUE_LABEL}\s*[:\-—]?\s*{_DMY}", text, re.I)
    if m:
        return _slash_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def _explicit_invoice_date(raw_text: str) -> date | None:
    text = raw_text or ""
    label = r"(?:invoice\s*date|dated|date)"
    m = re.search(rf"{label}\s*[:\-—]?\s*{_ISO}", text, re.I)
    if m:
        return _safe_date(int(m.group(1)[:4]), int(m.group(1)[5:7]), int(m.group(1)[8:10]))
    m = re.search(rf"{label}\s*[:\-—]?\s*{_DMY}", text, re.I)
    if m:
        return _slash_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def _payment_term_days(raw_text: str) -> int | None:
    m = re.search(r"\bnet\s*(\d{1,3})\b", raw_text or "", re.I)
    return int(m.group(1)) if m else None


def _resolve_due_date(result: dict, raw_text: str) -> tuple[date | None, str | None]:
    """Return (due_date, source) where source explains a derived date."""
    parsed = _date(result.get("due_date"))
    if parsed:
        return parsed, "document"
    explicit = _explicit_due_date(raw_text)
    if explicit:
        return explicit, "document_text"
    days = _payment_term_days(raw_text)
    if days is not None:
        base = _date(result.get("invoice_date")) or _explicit_invoice_date(raw_text)
        if base:
            return base + timedelta(days=days), f"terms_net_{days}"
    return None, None


_VISION_SYSTEM = (
    "You are the Vision Verification Agent of an accounts-payable system. "
    "Read the rendered invoice page image directly and return JSON only. "
    "Use null for any field not clearly visible on the page."
)

_VISION_PROMPT = """Return a JSON object with these keys:
{
  "vendor_name": string or null,
  "invoice_number": string or null,
  "amount": number or null,
  "tax_amount": number or null,
  "invoice_date": "YYYY-MM-DD" or null,
  "due_date": "YYYY-MM-DD" or null,
  "po_number": string or null,
  "confidence": 0.0-1.0,
  "reasoning": string
}"""

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def _resolve_document_path(state: dict, invoice: Invoice) -> Path | None:
    if invoice.file_path:
        upload_root = Path(settings.upload_dir).resolve()
        candidate = (upload_root / invoice.file_path).resolve()
        if candidate.is_relative_to(upload_root) and candidate.is_file():
            return candidate
    raw_fp = state.get("file_path")
    if raw_fp:
        p = Path(str(raw_fp))
        if p.is_file():
            return p
    return None


def _has_ambiguous_slash_date(raw_text: str) -> bool:
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", raw_text or ""):
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= 12 and 1 <= b <= 12 and a != b:
            return True
    return False


def _vision_trigger_reason(
    state: dict, raw_text: str, result: dict, doc_path: Path | None
) -> str | None:
    if state.get("document_type", "invoice") != "invoice" or doc_path is None:
        return None
    if state.get("is_scanned_pdf"):
        return "scanned_pdf"
    conf = float(result.get("confidence") or 0.0)
    if conf < 0.85 or result.get("rule_fired") == "llm_unavailable":
        return "low_ocr_confidence"
    vendor = str(result.get("vendor_name") or "").strip()
    inv_num = str(result.get("invoice_number") or "").strip()
    amt = _dec(result.get("amount")) or Decimal("0")
    if not vendor or not inv_num or amt <= 0:
        return "missing_core_fields"
    if doc_path.suffix.lower() in _IMAGE_SUFFIXES and _has_ambiguous_slash_date(raw_text):
        return "ambiguous_scan_date"
    return None


def _maybe_run_vision_verify(
    state: dict,
    db: Session,
    invoice: Invoice,
    raw_text: str,
    result: dict,
) -> dict:
    doc_path = _resolve_document_path(state, invoice)
    trigger = _vision_trigger_reason(state, raw_text, result, doc_path)
    if trigger is None or doc_path is None:
        return result

    invoice_id = invoice.id
    bus.publish(
        invoice_id,
        {
            "type": "agent_started",
            "agent": "extraction",
            "action": "vision_verify",
            "status": "running",
            "invoice_status": "extracting",
        },
    )

    try:
        png_bytes, _ = render_document_page_png(str(doc_path), page_index=0, dpi=180)
        vres, v_ms = llm.complete_vision_json(
            settings.llm_vision_model,
            _VISION_SYSTEM,
            f"Escalation trigger: {trigger}.\n{_VISION_PROMPT}",
            png_bytes,
        )
    except (OCRError, ValueError, llm.LLMError) as exc:
        reason = f"Vision escalation ({trigger}) unavailable: {exc}"
        record_audit(
            db,
            invoice_id=invoice_id,
            agent_name="extraction",
            action="vision_verify",
            reasoning=reason,
            rule_fired="vision_unavailable",
            confidence=0.3,
            input_data={"trigger": trigger, "model": settings.llm_vision_model},
            output_data={"recovered_fields": []},
            duration_ms=0,
        )
        bus.publish(
            invoice_id,
            {
                "type": "agent_done",
                "agent": "extraction",
                "action": "vision_verify",
                "status": "done",
                "rule_fired": "vision_unavailable",
                "reasoning": reason,
                "confidence": 0.3,
                "duration_ms": 0,
            },
        )
        return result

    v_conf = max(0.0, min(1.0, float(vres.get("confidence") or 0.0)))
    recovered: list[str] = []

    if not invoice.vendor_name and str(vres.get("vendor_name") or "").strip():
        invoice.vendor_name = str(vres["vendor_name"]).strip()[:255]
        result["vendor_name"] = invoice.vendor_name
        recovered.append("vendor_name")

    if not invoice.invoice_number and str(vres.get("invoice_number") or "").strip():
        invoice.invoice_number = str(vres["invoice_number"]).strip()[:64]
        result["invoice_number"] = invoice.invoice_number
        recovered.append("invoice_number")

    if not invoice.po_number and str(vres.get("po_number") or "").strip():
        invoice.po_number = str(vres["po_number"]).strip()
        result["po_number"] = invoice.po_number
        recovered.append("po_number")

    if invoice.tax_amount is None:
        v_tax = _dec(vres.get("tax_amount"))
        if v_tax is not None:
            invoice.tax_amount = v_tax
            result["tax_amount"] = float(v_tax)
            recovered.append("tax_amount")

    v_amt = _dec(vres.get("amount"))
    if (invoice.amount is None or invoice.amount <= 0) and v_amt is not None and v_amt > 0:
        invoice.amount = v_amt
        result["amount"] = float(v_amt)
        recovered.append("amount")

    v_inv_date = _date(vres.get("invoice_date"))
    if v_inv_date is not None and (
        invoice.invoice_date is None
        or (trigger == "ambiguous_scan_date" and v_conf >= 0.85 and v_inv_date != invoice.invoice_date)
    ):
        invoice.invoice_date = v_inv_date
        result["invoice_date"] = v_inv_date.isoformat()
        recovered.append("invoice_date")

    v_due_date = _date(vres.get("due_date"))
    if invoice.due_date is None and v_due_date is not None:
        invoice.due_date = v_due_date
        result["due_date"] = v_due_date.isoformat()
        result["due_date_source"] = "vision"
        recovered.append("due_date")

    if recovered:
        invoice.extracted_data = result
        invoice.confidence_score = max(float(invoice.confidence_score or 0.0), v_conf)

    rule_fired = "vision_field_recovered" if recovered else "vision_verified"
    v_reasoning = str(vres.get("reasoning") or "").strip() or (
        f"Vision model ({settings.llm_vision_model}) inspected page image ({trigger}); "
        + (f"recovered {', '.join(recovered)}." if recovered else "confirmed OCR extraction.")
    )

    record_audit(
        db,
        invoice_id=invoice_id,
        agent_name="extraction",
        action="vision_verify",
        reasoning=v_reasoning,
        rule_fired=rule_fired,
        confidence=v_conf,
        input_data={"trigger": trigger, "model": settings.llm_vision_model},
        output_data={"recovered_fields": recovered},
        duration_ms=v_ms,
    )
    bus.publish(
        invoice_id,
        {
            "type": "agent_done",
            "agent": "extraction",
            "action": "vision_verify",
            "status": "done",
            "rule_fired": rule_fired,
            "reasoning": v_reasoning,
            "confidence": v_conf,
            "duration_ms": v_ms,
        },
    )
    return result


def run(state: dict, db: Session) -> dict:
    invoice_id = state["invoice_id"]
    raw_text = state.get("raw_text", "")
    doc_type = state.get("document_type", "invoice")
    invoice = db.get(Invoice, invoice_id)

    bus.publish(
        invoice_id,
        {
            "type": "agent_started",
            "agent": "extraction",
            "action": "extract_fields",
            "status": "running",
            "invoice_status": "extracting",
        },
    )

    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": f"{_SCHEMA_HINT}\n\nDocument text:\n{raw_text[:6000]}"},
    ]

    try:
        result, duration_ms = llm.complete_json(settings.llm_reasoning_model, messages)
    except llm.LLMError as e:
        # Deterministic degradation for ANY upstream failure (retries already
        # exhausted for transient ones): recover labelled fields from the text
        # itself (same parsing semantics as the stub, so duplicate/fraud
        # checks stay consistent), low confidence, llm_unavailable marker.
        # The request still completes — it never 500s on an upstream outage.
        result = llm.fallback_extract(raw_text)
        duration_ms = 0
        result["reasoning"] = f"{result['reasoning']} (upstream: {e})"

    confidence = float(result.get("confidence", 0.0))
    reasoning = str(result.get("reasoning", ""))

    # Persist extracted fields to the Invoice row (validation reads these).
    invoice.vendor_name = str(result.get("vendor_name") or "")[:255]
    invoice.vendor_email = result.get("vendor_email")
    invoice.invoice_number = str(result.get("invoice_number") or "")[:64]
    invoice.amount = _dec(result.get("amount")) or Decimal("0")
    invoice.currency = str(result.get("currency") or "USD")[:8]
    invoice.tax_amount = _dec(result.get("tax_amount"))
    invoice.invoice_date = _date(result.get("invoice_date"))
    invoice.due_date, due_source = _resolve_due_date(result, raw_text)
    if due_source and due_source != "document":
        result["due_date_source"] = due_source
        result["due_date"] = invoice.due_date.isoformat() if invoice.due_date else None
    invoice.po_number = result.get("po_number")
    invoice.extracted_data = result
    invoice.confidence_score = confidence

    # Persist line items (fresh invoice — clear guards against re-run duplicates).
    invoice.line_items.clear()
    for li in result.get("line_items") or []:
        invoice.line_items.append(
            LineItem(
                description=str(li.get("description") or "")[:255],
                quantity=_dec(li.get("quantity")) or Decimal("0"),
                unit_price=_dec(li.get("unit_price")) or Decimal("0"),
                total=_dec(li.get("total")) or Decimal("0"),
            )
        )

    record_audit(
        db,
        invoice_id=invoice_id,
        agent_name="extraction",
        action="extract_fields",
        reasoning=reasoning,
        rule_fired=result.get("rule_fired"),
        confidence=confidence,
        input_data={"document_type": doc_type, "raw_text_preview": raw_text[:500]},
        output_data={
            "vendor_name": result.get("vendor_name"),
            "invoice_number": result.get("invoice_number"),
            "amount": result.get("amount"),
            "po_number": result.get("po_number"),
        },
        duration_ms=duration_ms,
    )

    bus.publish(
        invoice_id,
        {
            "type": "agent_done",
            "agent": "extraction",
            "action": "extract_fields",
            "status": "done",
            "reasoning": reasoning,
            "confidence": confidence,
            "vendor_name": invoice.vendor_name,
            "amount": float(invoice.amount),
            "duration_ms": duration_ms,
        },
    )

    result = _maybe_run_vision_verify(state, db, invoice, raw_text, result)

    return {
        "extracted_data": result,
        "current_step": "extraction",
        "confidence_scores": {**state.get("confidence_scores", {}), "extraction": float(invoice.confidence_score or confidence)},
    }
