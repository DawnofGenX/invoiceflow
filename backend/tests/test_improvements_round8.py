"""Tests for Round 8 improvements: vendor/authority fixes, scanned PDF + PNG preview + vision, exception triage/waiver, and controls/PO ledger."""
from __future__ import annotations

import io
from decimal import Decimal

import pymupdf
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.agents.orchestrator import process_invoice
from app.config import settings
from app.database import SessionLocal
from app.models import ApprovalRequest, AuditLog, Invoice, InvoiceStatus


def _login_headers(client, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": settings.demo_password},
    )
    assert resp.status_code == 200, resp.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _make_scanned_pdf(lines: list[str]) -> bytes:
    """Create a genuine text-layer-free PDF containing only a rasterized PNG page."""
    img = Image.new("RGB", (900, 600), "white")
    draw = ImageDraw.Draw(img)
    y = 40
    for line in lines:
        draw.text((40, y), line, fill="black")
        y += 34
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(pymupdf.Rect(36, 36, 576, 420), stream=img_buf.getvalue())
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_rejected_and_held_invoices_do_not_establish_vendor_history(anon_client):
    with SessionLocal() as db:
        db.add(
            Invoice(
                invoice_number="INV-REJ-1",
                vendor_name="Ghost Vendor Inc",
                amount=Decimal("200.00"),
                status=InvoiceStatus.REJECTED.value,
            )
        )
        db.add(
            Invoice(
                invoice_number="INV-HOLD-1",
                vendor_name="Ghost Vendor Inc",
                amount=Decimal("300.00"),
                status=InvoiceStatus.NEEDS_REVIEW.value,
            )
        )
        inv = Invoice(
            invoice_number="TMP-GHOST",
            vendor_name="",
            amount=Decimal("0"),
            status=InvoiceStatus.PENDING.value,
        )
        db.add(inv)
        db.commit()
        text = """INVOICE
Ghost Vendor Inc
Invoice Number: INV-GHOST-2
Item             Qty   Unit Price   Total
Widget           2     125.00       250.00
Total: $250.00
"""
        process_invoice(db, inv.id, "ghost.pdf", text)
        refreshed = db.get(Invoice, inv.id)
        assert refreshed.status == InvoiceStatus.AWAITING_APPROVAL.value
        req = db.execute(
            select(ApprovalRequest).where(ApprovalRequest.invoice_id == inv.id)
        ).scalar_one()
        assert "New vendor" in (req.reason or "")


def test_new_vendor_high_value_enforces_dual_authority(anon_client):
    with SessionLocal() as db:
        inv = Invoice(
            invoice_number="TMP-NV-DUAL",
            vendor_name="",
            amount=Decimal("0"),
            status=InvoiceStatus.PENDING.value,
        )
        db.add(inv)
        db.commit()
        text = """INVOICE
Brand New Heavy Equipment Co
Invoice Number: INV-NV-15000
Item             Qty   Unit Price   Total
Crane Rental     1     15000.00     15000.00
Total: $15000.00
"""
        process_invoice(db, inv.id, "nv-dual.pdf", text)
        req = db.execute(
            select(ApprovalRequest).where(ApprovalRequest.invoice_id == inv.id)
        ).scalar_one()
        req_id = req.id

    manager = _login_headers(anon_client, "maya.raman@invoiceflow.demo")
    admin1 = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")
    admin2 = _login_headers(anon_client, "priya.nair@invoiceflow.demo")

    queue = anon_client.get("/api/approvals/", headers=manager).json()
    item = next(r for r in queue if r["id"] == req_id)
    assert item["required_role"] == "dual"
    assert item["required_signatures"] == 2
    assert item["can_current_user_decide"] is False

    r_mgr = anon_client.post(
        f"/api/approvals/{req_id}/decide",
        json={"decision": "approve", "comment": "manager attempt"},
        headers=manager,
    )
    assert r_mgr.status_code == 403

    r_a1 = anon_client.post(
        f"/api/approvals/{req_id}/decide",
        json={"decision": "approve", "comment": "first admin"},
        headers=admin1,
    )
    assert r_a1.status_code == 200
    assert r_a1.json()["invoice_status"] == "awaiting_approval"
    assert r_a1.json()["signed"] == 1

    r_a2 = anon_client.post(
        f"/api/approvals/{req_id}/decide",
        json={"decision": "approve", "comment": "second admin"},
        headers=admin2,
    )
    assert r_a2.status_code == 200
    assert r_a2.json()["invoice_status"] == "payment_scheduled"


def test_scanned_pdf_upload_vision_verify_and_png_preview(anon_client):
    admin = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")
    assert anon_client.post("/api/seed/", headers=admin).status_code == 200
    pdf_bytes = _make_scanned_pdf(
        [
            "INVOICE",
            "Acme Industrial Supply",
            "Invoice Number: INV-SCAN-99",
            "PO Number: PO-1042",
            "Steel Bracket   10   15.00   150.00",
            "Hex Bolts M8    200  1.50    300.00",
            "Total: $450.00",
        ]
    )
    resp = anon_client.post(
        "/api/invoices/upload",
        files={"file": ("scanned-acme.pdf", pdf_bytes, "application/pdf")},
        headers=admin,
    )
    assert resp.status_code == 201, resp.text
    invoice_id = resp.json()["invoice_id"]

    detail = anon_client.get(f"/api/invoices/{invoice_id}", headers=admin).json()
    actions = [e["action"] for e in detail["audit_entries"]]
    assert "vision_verify" in actions

    # Preview endpoint auth + PNG bytes + page bounds
    unauth = anon_client.get(f"/api/invoices/{invoice_id}/document/preview")
    assert unauth.status_code == 401

    prev = anon_client.get(
        f"/api/invoices/{invoice_id}/document/preview?page=0", headers=admin
    )
    assert prev.status_code == 200
    assert prev.headers["content-type"] == "image/png"
    assert prev.headers["x-page-count"] == "1"
    assert prev.content[:8] == b"\x89PNG\r\n\x1a\n"

    bad_page = anon_client.get(
        f"/api/invoices/{invoice_id}/document/preview?page=5", headers=admin
    )
    assert bad_page.status_code == 400


def test_exception_triage_and_resolution_ladder(anon_client):
    admin1 = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")
    assert anon_client.post("/api/seed/", headers=admin1).status_code == 200
    # 1) Create a needs_review invoice via PO mismatch (< $500)
    with SessionLocal() as db:
        inv_low = Invoice(
            invoice_number="TMP-LOW-EX",
            vendor_name="",
            amount=Decimal("0"),
            status=InvoiceStatus.PENDING.value,
        )
        inv_high = Invoice(
            invoice_number="TMP-HIGH-EX",
            vendor_name="",
            amount=Decimal("0"),
            status=InvoiceStatus.PENDING.value,
        )
        inv_dup = Invoice(
            invoice_number="TMP-DUP-EX",
            vendor_name="",
            amount=Decimal("0"),
            status=InvoiceStatus.PENDING.value,
        )
        db.add_all([inv_low, inv_high, inv_dup])
        db.commit()

        low_id, high_id, dup_id = inv_low.id, inv_high.id, inv_dup.id
        process_invoice(
            db,
            low_id,
            "low_ex.pdf",
            """INVOICE
Acme Industrial Supply
Invoice Number: INV-EX-300
PO Number: PO-9999
Item             Qty   Unit Price   Total
Valve            1     300.00       300.00
Total: $300.00
""",
        )
        process_invoice(
            db,
            high_id,
            "high_ex.pdf",
            """INVOICE
Cobalt Logistics
Invoice Number: INV-EX-12500
PO Number: PO-9999
Item             Qty   Unit Price   Total
Freight          1     12500.00     12500.00
Total: $12500.00
""",
        )
        process_invoice(
            db,
            dup_id,
            "dup_ex.pdf",
            """INVOICE
Acme Industrial Supply
Invoice Number: INV-2024-900
Item             Qty   Unit Price   Total
Bracket          10    40.00        400.00
Total: $400.00
""",
        )

    # Triage brief must exist BEFORE orchestrator finalize
    low_detail = anon_client.get(f"/api/invoices/{low_id}", headers=admin1).json()
    assert low_detail["status"] == "needs_review"
    entries = low_detail["audit_entries"]
    assert entries[-1]["agent_name"] == "orchestrator"
    assert entries[-1]["rule_fired"] == "validation_failed"
    assert any(
        e["agent_name"] == "triage" and e["rule_fired"] == "triage_brief"
        for e in entries
    )

    viewer = _login_headers(anon_client, "auditor@invoiceflow.demo")
    manager = _login_headers(anon_client, "maya.raman@invoiceflow.demo")
    admin1 = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")
    admin2 = _login_headers(anon_client, "priya.nair@invoiceflow.demo")

    # Exceptions queue lists all 3
    exc_list = anon_client.get("/api/approvals/exceptions", headers=manager).json()
    ids = {row["invoice_id"] for row in exc_list}
    assert {low_id, high_id, dup_id}.issubset(ids)

    # Viewer blocked (403)
    r_view = anon_client.post(
        f"/api/invoices/{low_id}/resolve-exception",
        json={"decision": "waive", "reason": "Viewer cannot waive controls"},
        headers=viewer,
    )
    assert r_view.status_code == 403

    # Short justification blocked (422)
    r_short = anon_client.post(
        f"/api/invoices/{low_id}/resolve-exception",
        json={"decision": "waive", "reason": "short"},
        headers=manager,
    )
    assert r_short.status_code == 422

    # Manager cannot waive duplicate_detected (403), but Admin can reject
    r_mgr_dup = anon_client.post(
        f"/api/invoices/{dup_id}/resolve-exception",
        json={"decision": "waive", "reason": "Attempt to waive duplicate control"},
        headers=manager,
    )
    assert r_mgr_dup.status_code == 403
    r_rej_dup = anon_client.post(
        f"/api/invoices/{dup_id}/resolve-exception",
        json={"decision": "reject", "reason": "Confirmed duplicate"},
        headers=manager,
    )
    assert r_rej_dup.status_code == 200
    assert r_rej_dup.json()["invoice_status"] == "rejected"

    # Manager waives <$500 PO mismatch -> payment_scheduled, NOT counted as automated!
    r_mgr_low = anon_client.post(
        f"/api/invoices/{low_id}/resolve-exception",
        json={"decision": "waive", "reason": "Verified verbal PO amendment with buyer"},
        headers=manager,
    )
    assert r_mgr_low.status_code == 200
    assert r_mgr_low.json()["invoice_status"] == "payment_scheduled"

    # Second resolution attempt -> 409
    r_again = anon_client.post(
        f"/api/invoices/{low_id}/resolve-exception",
        json={"decision": "reject", "reason": "Too late"},
        headers=admin1,
    )
    assert r_again.status_code == 409

    dash = anon_client.get("/api/dashboard/", headers=viewer).json()
    audit_sum = anon_client.get("/api/audit/summary", headers=viewer).json()
    # 3 seeded paid invoices are automated; low_id was waived by human so must NOT be automated
    assert dash["auto_approved"] == 3
    assert dash["human_signed"] == 1
    assert audit_sum["automated_invoices"] == 3
    assert audit_sum["human_review_invoices"] == 1

    # Admin waives $12,500 exception -> 1/2 dual pending, requires 2nd admin
    r_a1_high = anon_client.post(
        f"/api/invoices/{high_id}/resolve-exception",
        json={"decision": "waive", "reason": "Emergency freight approved by CFO"},
        headers=admin1,
    )
    assert r_a1_high.status_code == 200
    high_res = r_a1_high.json()
    assert high_res["invoice_status"] == "awaiting_approval"
    assert high_res["required_role"] == "dual"
    assert high_res["signed_count"] == 1
    assert high_res["required_signatures"] == 2
    req_id = high_res["approval_request_id"]

    # Same admin cannot sign 2/2 (409)
    r_dup_sig = anon_client.post(
        f"/api/approvals/{req_id}/decide",
        json={"decision": "approve", "comment": "self second sign"},
        headers=admin1,
    )
    assert r_dup_sig.status_code == 409

    # Second admin completes 2/2
    r_a2_high = anon_client.post(
        f"/api/approvals/{req_id}/decide",
        json={"decision": "approve", "comment": "Second admin countersign"},
        headers=admin2,
    )
    assert r_a2_high.status_code == 200
    assert r_a2_high.json()["invoice_status"] == "payment_scheduled"


def test_controls_and_purchase_orders_endpoints(anon_client):
    assert anon_client.get("/api/purchase-orders/").status_code == 401
    assert anon_client.get("/api/controls/rules").status_code == 401

    admin = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")
    assert anon_client.post("/api/seed/", headers=admin).status_code == 200
    viewer = _login_headers(anon_client, "auditor@invoiceflow.demo")
    pos = anon_client.get("/api/purchase-orders/", headers=viewer)
    assert pos.status_code == 200
    po_list = pos.json()
    assert len(po_list) == 3
    assert {p["po_number"] for p in po_list} == {"PO-1042", "PO-2210", "PO-3301"}

    detail = anon_client.get("/api/purchase-orders/PO-1042", headers=viewer)
    assert detail.status_code == 200
    assert len(detail.json()["line_items"]) == 2
    assert anon_client.get("/api/purchase-orders/PO-DOES-NOT-EXIST", headers=viewer).status_code == 404

    rules = anon_client.get("/api/controls/rules", headers=viewer)
    assert rules.status_code == 200
    body = rules.json()
    assert len(body["approval_rules"]) == 4
    assert len(body["validation_controls"]) == 6
    assert body["tolerances"]["po_price_tolerance_pct"] == 5.0
