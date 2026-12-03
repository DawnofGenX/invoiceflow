"""Tests for source document retention, validation, and authenticated retrieval."""
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import AuditLog, Invoice, InvoiceStatus

SAMPLES = Path(__file__).resolve().parent.parent / "demo-data" / "sample_invoices"
MISSING_DETAIL = "The source document was not retained for this invoice"


def _make_png_invoice_bytes() -> bytes:
    """Create a valid PNG containing readable invoice text for Tesseract."""
    img = Image.new("RGB", (600, 180), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), "INVOICE INV-PNG-001", fill="black")
    draw.text((20, 55), "Vendor: Acme Industrial Supply", fill="black")
    draw.text((20, 90), "Amount: $450.00", fill="black")
    draw.text((20, 125), "PO: PO-1042", fill="black")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_upload_retains_pdf_and_serves_same_bytes(client):
    raw = (SAMPLES / "sample-clean.pdf").read_bytes()
    res = client.post(
        "/api/invoices/upload",
        files={"file": ("invoice-1042.pdf", raw, "application/pdf")},
    )
    assert res.status_code == 201, res.text
    invoice_id = res.json()["invoice_id"]

    detail = client.get(f"/api/invoices/{invoice_id}").json()
    assert detail["file_path"] == f"{invoice_id}/invoice-1042.pdf"

    retained = Path(settings.upload_dir) / invoice_id / "invoice-1042.pdf"
    assert retained.is_file()
    assert retained.read_bytes() == raw

    doc = client.get(f"/api/invoices/{invoice_id}/document")
    assert doc.status_code == 200
    assert doc.headers["content-type"].startswith("application/pdf")
    assert doc.headers["content-disposition"] == 'inline; filename="invoice-1042.pdf"'
    assert doc.content == raw


def test_upload_retains_png_and_sniffs_content_type(client):
    png_bytes = _make_png_invoice_bytes()
    res = client.post(
        "/api/invoices/upload",
        files={"file": ("scan.png", png_bytes, "image/png")},
    )
    assert res.status_code == 201, res.text
    invoice_id = res.json()["invoice_id"]

    doc = client.get(f"/api/invoices/{invoice_id}/document")
    assert doc.status_code == 200
    assert doc.headers["content-type"] == "image/png"
    assert doc.headers["content-disposition"] == 'inline; filename="scan.png"'
    assert doc.content == png_bytes


def test_document_requires_authentication(anon_client, client):
    raw = (SAMPLES / "sample-clean.pdf").read_bytes()
    res = client.post(
        "/api/invoices/upload",
        files={"file": ("auth-check.pdf", raw, "application/pdf")},
    )
    assert res.status_code == 201
    invoice_id = res.json()["invoice_id"]

    unauth = anon_client.get(f"/api/invoices/{invoice_id}/document")
    assert unauth.status_code == 401


def test_oversize_upload_returns_413(client):
    oversize = b"%PDF-1.4\n" + (b"0" * (10 * 1024 * 1024))
    assert len(oversize) > 10 * 1024 * 1024

    res = client.post(
        "/api/invoices/upload",
        files={"file": ("huge.pdf", oversize, "application/pdf")},
    )
    assert res.status_code == 413
    assert res.json() == {"detail": "File exceeds the 10 MB limit"}


def test_magic_byte_mismatch_returns_415_and_leaves_no_row(client):
    png_bytes = _make_png_invoice_bytes()
    with SessionLocal() as db:
        before_ids = set(db.execute(select(Invoice.id)).scalars())

    res = client.post(
        "/api/invoices/upload",
        files={"file": ("disguised.pdf", png_bytes, "application/pdf")},
    )
    assert res.status_code == 415
    assert res.json() == {
        "detail": "Unsupported file type: expected PDF, PNG, JPEG, TIFF or WebP"
    }

    with SessionLocal() as db:
        after_ids = set(db.execute(select(Invoice.id)).scalars())
    assert after_ids == before_ids


def test_unknown_magic_bytes_returns_415(client):
    res = client.post(
        "/api/invoices/upload",
        files={"file": ("garbage.pdf", b"NOT_A_REAL_PDF_FILE", "application/pdf")},
    )
    assert res.status_code == 415
    assert res.json() == {
        "detail": "Unsupported file type: expected PDF, PNG, JPEG, TIFF or WebP"
    }


def test_missing_retained_file_returns_404(client):
    raw = (SAMPLES / "sample-clean.pdf").read_bytes()
    res = client.post(
        "/api/invoices/upload",
        files={"file": ("gone.pdf", raw, "application/pdf")},
    )
    assert res.status_code == 201
    invoice_id = res.json()["invoice_id"]

    retained = Path(settings.upload_dir) / invoice_id / "gone.pdf"
    retained.unlink()

    doc = client.get(f"/api/invoices/{invoice_id}/document")
    assert doc.status_code == 404
    assert doc.json() == {"detail": MISSING_DETAIL}


def test_path_traversal_filename_is_neutralised(client):
    raw = (SAMPLES / "sample-clean.pdf").read_bytes()
    upload_root = Path(settings.upload_dir).resolve()

    for evil_name in ("..%2F..%2Fescape.pdf", "../../x", "..%2F"):
        res = client.post(
            "/api/invoices/upload",
            files={"file": (evil_name, raw, "application/pdf")},
        )
        assert res.status_code in (201, 400), f"{evil_name}: {res.text}"
        if res.status_code == 201:
            invoice_id = res.json()["invoice_id"]
            detail = client.get(f"/api/invoices/{invoice_id}").json()
            stored = detail["file_path"]
            assert ".." not in stored
            resolved = (upload_root / stored).resolve()
            invoice_dir = (upload_root / invoice_id).resolve()
            assert resolved.is_relative_to(invoice_dir)
            assert resolved.is_file()


def test_legacy_bare_filename_returns_404_not_500(client):
    with SessionLocal() as db:
        legacy = Invoice(
            invoice_number="INV-LEGACY-1",
            vendor_name="Legacy Vendor",
            amount=Decimal("100.00"),
            status=InvoiceStatus.PAID.value,
            raw_text="Legacy OCR text",
            file_path="invoice.pdf",
        )
        db.add(legacy)
        db.commit()
        legacy_id = legacy.id

    doc = client.get(f"/api/invoices/{legacy_id}/document")
    assert doc.status_code == 404
    assert doc.json() == {"detail": MISSING_DETAIL}


def test_row_pointing_outside_upload_dir_returns_404(client, tmp_path):
    outside_file = tmp_path / "outside-secret.pdf"
    outside_file.write_bytes(b"%PDF-1.4\nsecret")

    with SessionLocal() as db:
        evil = Invoice(
            invoice_number="INV-TRAV-1",
            vendor_name="Traversal Vendor",
            amount=Decimal("50.00"),
            status=InvoiceStatus.PAID.value,
            raw_text="Traversal OCR text",
            file_path="../outside-secret.pdf",
        )
        db.add(evil)
        db.commit()
        evil_id = evil.id

    doc = client.get(f"/api/invoices/{evil_id}/document")
    assert doc.status_code == 404
    assert doc.json() == {"detail": MISSING_DETAIL}


def test_batch_upload_retains_each_accepted_file(client):
    clean = (SAMPLES / "sample-clean.pdf").read_bytes()
    new_v = (SAMPLES / "sample-new-vendor.pdf").read_bytes()
    png_bytes = _make_png_invoice_bytes()

    res = client.post(
        "/api/invoices/upload-batch",
        files=[
            ("files", ("batch-1.pdf", clean, "application/pdf")),
            ("files", ("disguised.pdf", png_bytes, "application/pdf")),
            ("files", ("batch-2.pdf", new_v, "application/pdf")),
        ],
    )
    assert res.status_code == 201, res.text
    payload = res.json()
    assert payload["accepted"] == 2
    assert payload["failed"] == 1

    for item in payload["results"]:
        if item["status"] == "pending":
            doc = client.get(f"/api/invoices/{item['invoice_id']}/document")
            assert doc.status_code == 200
            assert doc.headers["content-type"].startswith("application/pdf")


def test_copy_failure_keeps_legacy_behaviour_and_records_error(client, monkeypatch):
    import app.api.invoices as invoices_mod

    def fail_copy(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(invoices_mod.shutil, "copyfile", fail_copy)

    raw = (SAMPLES / "sample-clean.pdf").read_bytes()
    res = client.post(
        "/api/invoices/upload",
        files={"file": ("copy-fail.pdf", raw, "application/pdf")},
    )
    assert res.status_code == 201, res.text
    invoice_id = res.json()["invoice_id"]

    detail = client.get(f"/api/invoices/{invoice_id}").json()
    assert detail["file_path"] == "copy-fail.pdf"

    with SessionLocal() as db:
        actions = list(
            db.execute(
                select(AuditLog.action).where(AuditLog.invoice_id == invoice_id)
            ).scalars()
        )
    assert "document_retention_error" in actions

    doc = client.get(f"/api/invoices/{invoice_id}/document")
    assert doc.status_code == 404
    assert doc.json() == {"detail": MISSING_DETAIL}
