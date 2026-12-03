"""Tests for approval authority bands, dual signatures, state guards, and audit reconstruction."""
from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.orchestrator import process_invoice
from app.config import settings
from app.database import SessionLocal
from app.models import (
    ApprovalRequest,
    ApprovalStatus,
    AuditLog,
    Invoice,
    InvoiceStatus,
    Payment,
    User,
)


def _login_headers(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": settings.demo_password,
            "set_cookie": False,
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _seed_approval_band(
    *,
    invoice_number: str,
    vendor_name: str,
    amount: str,
    reason: str = "Seeded for authority test",
) -> tuple[str, str]:
    """Create a pending invoice + approval request directly in the DB."""
    with SessionLocal() as db:
        inv = Invoice(
            invoice_number=invoice_number,
            vendor_name=vendor_name,
            amount=Decimal(amount),
            status=InvoiceStatus.AWAITING_APPROVAL.value,
        )
        db.add(inv)
        db.flush()
        req = ApprovalRequest(
            invoice_id=inv.id,
            status=ApprovalStatus.PENDING.value,
            amount_threshold=Decimal(amount),
            reason=reason,
        )
        db.add(req)
        db.commit()
        return req.id, inv.id


def test_under_500_auto_never_queues(anon_client):
    with SessionLocal() as db:
        prior = Invoice(
            invoice_number="INV-PRIOR-AUTO",
            vendor_name="Acme Industrial Supply",
            vendor_email="billing@acmeindustrial.com",
            amount=Decimal("400.00"),
            status=InvoiceStatus.PAID.value,
        )
        inv = Invoice(
            invoice_number="TMP-AUTO",
            vendor_name="",
            amount=Decimal("0"),
            status=InvoiceStatus.PENDING.value,
        )
        db.add_all([prior, inv])
        db.commit()

        text = """INVOICE
Acme Industrial Supply
Invoice Number: INV-2024-450
Item             Qty   Unit Price   Total
Steel Bracket    10    15.00        150.00
Hex Bolts M8     200   1.50         300.00
Total: $450.00
"""
        process_invoice(db, inv.id, "auto.pdf", text)
        refreshed = db.get(Invoice, inv.id)
        assert refreshed is not None
        assert refreshed.status == InvoiceStatus.PAYMENT_SCHEDULED.value
        queued = db.execute(
            select(ApprovalRequest).where(ApprovalRequest.invoice_id == inv.id)
        ).scalars().all()
        assert queued == []


def test_four_band_listing_and_authority_matrix(anon_client):
    req_mgr, inv_mgr = _seed_approval_band(
        invoice_number="INV-BAND-MGR",
        vendor_name="Baker Manufacturing",
        amount="2000.00",
        reason="tampered reason claiming dual",  # must be ignored
    )
    req_adm, inv_adm = _seed_approval_band(
        invoice_number="INV-BAND-ADM",
        vendor_name="Cobalt Logistics",
        amount="7500.00",
        reason="tampered reason claiming manager",  # must be ignored
    )
    req_dual, inv_dual = _seed_approval_band(
        invoice_number="INV-BAND-DUAL",
        vendor_name="Apex Heavy Freight",
        amount="12400.00",
        reason="tampered reason claiming manager",  # must be ignored
    )

    viewer = _login_headers(anon_client, "auditor@invoiceflow.demo")
    manager = _login_headers(anon_client, "maya.raman@invoiceflow.demo")
    admin_a = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")
    admin_b = _login_headers(anon_client, "priya.nair@invoiceflow.demo")

    # GET /api/approvals/ shape for viewer
    v_list = anon_client.get("/api/approvals/", headers=viewer)
    assert v_list.status_code == 200
    by_id = {item["id"]: item for item in v_list.json()}
    assert set(by_id) == {req_mgr, req_adm, req_dual}

    expected_keys = {
        "id",
        "invoice_id",
        "approver_id",
        "status",
        "amount_threshold",
        "reason",
        "created_at",
        "resolved_at",
        "required_role",
        "required_signatures",
        "signed_count",
        "approver",
        "signatures",
        "can_current_user_decide",
        "blocked_reason",
        "invoice",
    }
    for item in by_id.values():
        assert set(item.keys()) == expected_keys
        assert item["can_current_user_decide"] is False
        assert item["blocked_reason"]

    assert by_id[req_mgr]["required_role"] == "manager"
    assert by_id[req_mgr]["required_signatures"] == 1
    assert by_id[req_mgr]["invoice"] == {
        "invoice_number": "INV-BAND-MGR",
        "vendor_name": "Baker Manufacturing",
        "amount": 2000.0,
        "status": "awaiting_approval",
    }

    assert by_id[req_adm]["required_role"] == "admin"
    assert by_id[req_adm]["required_signatures"] == 1

    assert by_id[req_dual]["required_role"] == "dual"
    assert by_id[req_dual]["required_signatures"] == 2

    # Manager view: can decide manager band, blocked on admin and dual bands
    m_list = {item["id"]: item for item in anon_client.get("/api/approvals/", headers=manager).json()}
    assert m_list[req_mgr]["can_current_user_decide"] is True
    assert m_list[req_mgr]["blocked_reason"] is None
    assert m_list[req_adm]["can_current_user_decide"] is False
    assert "admin" in m_list[req_adm]["blocked_reason"].lower()
    assert m_list[req_dual]["can_current_user_decide"] is False
    assert "admin" in m_list[req_dual]["blocked_reason"].lower()

    # Viewer 403 on decide
    v_res = anon_client.post(
        f"/api/approvals/{req_mgr}/decide",
        json={"decision": "approve"},
        headers=viewer,
    )
    assert v_res.status_code == 403

    # Manager 403 on admin and dual bands (must name requirement)
    m_adm = anon_client.post(
        f"/api/approvals/{req_adm}/decide",
        json={"decision": "approve"},
        headers=manager,
    )
    assert m_adm.status_code == 403
    assert "admin" in m_adm.json()["detail"].lower()

    m_dual = anon_client.post(
        f"/api/approvals/{req_dual}/decide",
        json={"decision": "approve"},
        headers=manager,
    )
    assert m_dual.status_code == 403
    assert "admin" in m_dual.json()["detail"].lower()

    # Manager 200 on manager band and approver_id written
    m_ok = anon_client.post(
        f"/api/approvals/{req_mgr}/decide",
        json={"decision": "approve", "comment": "Within manager limit"},
        headers=manager,
    )
    assert m_ok.status_code == 200, m_ok.text
    assert m_ok.json()["approval_status"] == "approved"
    assert m_ok.json()["invoice_status"] == "payment_scheduled"
    assert m_ok.json()["signed"] == 1
    assert m_ok.json()["required"] == 1
    assert m_ok.json()["message"]

    with SessionLocal() as db:
        maya = db.execute(select(User).where(User.email == "maya.raman@invoiceflow.demo")).scalar_one()
        mgr_row = db.get(ApprovalRequest, req_mgr)
        assert mgr_row is not None
        assert mgr_row.approver_id == maya.id
        mgr_audit = db.execute(
            select(AuditLog).where(
                AuditLog.invoice_id == inv_mgr,
                AuditLog.agent_name == "human",
            )
        ).scalars().all()
        assert len(mgr_audit) == 1
        assert mgr_audit[0].action == "approval_signature"
        assert mgr_audit[0].rule_fired == "human_approval"
        assert "Maya Raman" in mgr_audit[0].reasoning

    # Second decide after manager-band resolution -> 409
    m_again = anon_client.post(
        f"/api/approvals/{req_mgr}/decide",
        json={"decision": "approve"},
        headers=admin_a,
    )
    assert m_again.status_code == 409
    assert m_again.json() == {"detail": "This request was already resolved"}

    # Admin 200 on admin band
    a_ok = anon_client.post(
        f"/api/approvals/{req_adm}/decide",
        json={"decision": "approve", "comment": "Freight verified"},
        headers=admin_a,
    )
    assert a_ok.status_code == 200, a_ok.text
    assert a_ok.json()["approval_status"] == "approved"
    assert a_ok.json()["invoice_status"] == "payment_scheduled"
    assert a_ok.json()["signed"] == 1
    assert a_ok.json()["required"] == 1

    # Second decide after admin-band resolution -> 409
    a_again = anon_client.post(
        f"/api/approvals/{req_adm}/decide",
        json={"decision": "reject"},
        headers=admin_b,
    )
    assert a_again.status_code == 409
    assert a_again.json() == {"detail": "This request was already resolved"}

    # Dual band: Admin A -> pending, signed 1
    d1 = anon_client.post(
        f"/api/approvals/{req_dual}/decide",
        json={"decision": "approve", "comment": "First sign-off"},
        headers=admin_a,
    )
    assert d1.status_code == 200, d1.text
    assert d1.json()["approval_status"] == "pending"
    assert d1.json()["invoice_status"] == "awaiting_approval"
    assert d1.json()["signed"] == 1
    assert d1.json()["required"] == 2
    assert d1.json()["message"]

    # Admin A trying again -> 409 without writing a second signature
    d_dup = anon_client.post(
        f"/api/approvals/{req_dual}/decide",
        json={"decision": "approve", "comment": "Double tap"},
        headers=admin_a,
    )
    assert d_dup.status_code == 409
    assert d_dup.json() == {"detail": "You already signed this decision"}

    # Admin A sees can_current_user_decide=False; Admin B sees True
    list_a = {item["id"]: item for item in anon_client.get("/api/approvals/", headers=admin_a).json()}
    assert list_a[req_dual]["signed_count"] == 1
    assert list_a[req_dual]["can_current_user_decide"] is False
    assert list_a[req_dual]["blocked_reason"] == "You already signed this decision"
    assert len(list_a[req_dual]["signatures"]) == 1
    assert list_a[req_dual]["signatures"][0]["name"] == "Daniel O'Keefe"

    list_b = {item["id"]: item for item in anon_client.get("/api/approvals/", headers=admin_b).json()}
    assert list_b[req_dual]["can_current_user_decide"] is True
    assert list_b[req_dual]["blocked_reason"] is None

    # Admin B -> approved and payment scheduled
    d2 = anon_client.post(
        f"/api/approvals/{req_dual}/decide",
        json={"decision": "approve", "comment": "Second sign-off"},
        headers=admin_b,
    )
    assert d2.status_code == 200, d2.text
    assert d2.json()["approval_status"] == "approved"
    assert d2.json()["invoice_status"] == "payment_scheduled"
    assert d2.json()["signed"] == 2
    assert d2.json()["required"] == 2

    # Third decide after dual resolution -> 409
    d3 = anon_client.post(
        f"/api/approvals/{req_dual}/decide",
        json={"decision": "approve"},
        headers=admin_b,
    )
    assert d3.status_code == 409
    assert d3.json() == {"detail": "This request was already resolved"}

    # Verify persistence: approver_id stayed first signer, payment scheduled, audit entries complete
    with SessionLocal() as db:
        daniel = db.execute(select(User).where(User.email == "daniel.okeefe@invoiceflow.demo")).scalar_one()
        dual_row = db.get(ApprovalRequest, req_dual)
        assert dual_row is not None
        assert dual_row.approver_id == daniel.id
        assert dual_row.resolved_at is not None

        pay = db.execute(select(Payment).where(Payment.invoice_id == inv_dual)).scalar_one_or_none()
        assert pay is not None
        assert pay.amount == Decimal("12400.00")

        dual_audits = db.execute(
            select(AuditLog)
            .where(AuditLog.invoice_id == inv_dual, AuditLog.agent_name == "human")
            .order_by(AuditLog.created_at.asc())
        ).scalars().all()
        assert len(dual_audits) == 3
        sig_entries = [e for e in dual_audits if e.action == "approval_signature"]
        final_entries = [e for e in dual_audits if e.action == "approve"]
        assert len(sig_entries) == 2
        assert all(e.rule_fired == "dual_signature_partial" for e in sig_entries)
        assert "Daniel O'Keefe" in sig_entries[0].reasoning
        assert "Priya Nair" in sig_entries[1].reasoning
        assert len(final_entries) == 1
        assert final_entries[0].rule_fired == "dual_approval"
        assert "Daniel O'Keefe" in final_entries[0].reasoning
        assert "Priya Nair" in final_entries[0].reasoning

    # Reconstructed signatures on GET /api/approvals/
    final_list = {item["id"]: item for item in anon_client.get("/api/approvals/", headers=admin_a).json()}
    dual_item = final_list[req_dual]
    assert dual_item["signed_count"] == 2
    assert dual_item["approver"]["name"] == "Daniel O'Keefe"
    assert [s["name"] for s in dual_item["signatures"]] == ["Daniel O'Keefe", "Priya Nair"]
    assert [s["comment"] for s in dual_item["signatures"]] == ["First sign-off", "Second sign-off"]
    assert dual_item["can_current_user_decide"] is False
    assert dual_item["blocked_reason"] == "This request was already resolved"


def test_dual_rejection_closes_in_one_signature(anon_client):
    req_dual, inv_dual = _seed_approval_band(
        invoice_number="INV-DUAL-REJ",
        vendor_name="Apex Heavy Freight",
        amount="12400.00",
    )
    admin_a = _login_headers(anon_client, "daniel.okeefe@invoiceflow.demo")
    admin_b = _login_headers(anon_client, "priya.nair@invoiceflow.demo")

    rej = anon_client.post(
        f"/api/approvals/{req_dual}/decide",
        json={"decision": "reject", "comment": "Unauthorised freight surcharge"},
        headers=admin_a,
    )
    assert rej.status_code == 200, rej.text
    assert rej.json()["approval_status"] == "rejected"
    assert rej.json()["invoice_status"] == "rejected"
    assert rej.json()["signed"] == 1
    assert rej.json()["required"] == 2

    # Second admin cannot decide after single rejection closed it
    after = anon_client.post(
        f"/api/approvals/{req_dual}/decide",
        json={"decision": "approve"},
        headers=admin_b,
    )
    assert after.status_code == 409
    assert after.json() == {"detail": "This request was already resolved"}

    with SessionLocal() as db:
        pay = db.execute(select(Payment).where(Payment.invoice_id == inv_dual)).scalar_one_or_none()
        assert pay is None
        entries = db.execute(
            select(AuditLog).where(AuditLog.invoice_id == inv_dual, AuditLog.agent_name == "human")
        ).scalars().all()
        assert len(entries) == 1
        assert entries[0].action == "approval_signature"
        assert entries[0].rule_fired == "human_rejection"
        assert "Daniel O'Keefe" in entries[0].reasoning


def test_new_vendor_under_500_requires_manager_authority(anon_client):
    # New vendor under $500 routes via new_vendor_verification -> manager
    with SessionLocal() as db:
        inv = Invoice(
            invoice_number="TMP-NV",
            vendor_name="",
            amount=Decimal("0"),
            status=InvoiceStatus.PENDING.value,
        )
        db.add(inv)
        db.commit()
        text = """INVOICE
Brand New Vendor LLC
Invoice Number: INV-NV-200
Item             Qty   Unit Price   Total
Consulting       2     100.00       200.00
Total: $200.00
"""
        process_invoice(db, inv.id, "nv.pdf", text)
        req = db.execute(
            select(ApprovalRequest).where(ApprovalRequest.invoice_id == inv.id)
        ).scalar_one()
        req_id = req.id

    viewer = _login_headers(anon_client, "auditor@invoiceflow.demo")
    manager = _login_headers(anon_client, "maya.raman@invoiceflow.demo")

    queue = anon_client.get("/api/approvals/", headers=manager).json()
    item = next(row for row in queue if row["id"] == req_id)
    assert item["required_role"] == "manager"
    assert item["required_signatures"] == 1
    assert item["can_current_user_decide"] is True

    assert (
        anon_client.post(
            f"/api/approvals/{req_id}/decide",
            json={"decision": "approve"},
            headers=viewer,
        ).status_code
        == 403
    )
    ok = anon_client.post(
        f"/api/approvals/{req_id}/decide",
        json={"decision": "approve", "comment": "Vendor verified"},
        headers=manager,
    )
    assert ok.status_code == 200
    assert ok.json()["invoice_status"] == "payment_scheduled"
