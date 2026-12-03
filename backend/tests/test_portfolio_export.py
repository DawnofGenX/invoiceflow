"""Tests for portfolio-level register export (JSON and PDF)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete

from app.config import settings
from app.database import SessionLocal
from app.models import AuditLog, Invoice, InvoiceStatus


def _login_as(client, email: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": settings.demo_password},
    )
    assert res.status_code == 200, res.text
    client.headers["Authorization"] = f"Bearer {res.json()['token']}"


def test_register_export_requires_auth(anon_client):
    res_json = anon_client.get("/api/exports/register")
    assert res_json.status_code == 401

    res_pdf = anon_client.get("/api/exports/register/?format=pdf")
    assert res_pdf.status_code == 401


def test_empty_database_export_json_and_pdf(anon_client):
    _login_as(anon_client, "auditor@invoiceflow.demo")

    res_json = anon_client.get("/api/exports/register")
    assert res_json.status_code == 200, res_json.text
    assert res_json.headers["content-type"].startswith("application/json")
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    assert (
        res_json.headers["content-disposition"]
        == f'attachment; filename="invoiceflow-register-{today}.json"'
    )

    payload = res_json.json()
    assert payload["product"] == "InvoiceFlow"
    assert payload["filters"] == {"status": None, "vendor": None}
    assert payload["totals"] == {
        "invoice_count": 0,
        "total_amount": "0.00",
        "by_status": {},
        "by_currency": {},
    }
    assert payload["invoices"] == []
    assert payload["rules_fired"] == []
    assert payload["agents"] == []

    # Trailing-slash alias with format=pdf on an empty register
    res_pdf = anon_client.get("/api/exports/register/?format=pdf")
    assert res_pdf.status_code == 200, res_pdf.text
    assert res_pdf.headers["content-type"] == "application/pdf"
    assert (
        res_pdf.headers["content-disposition"]
        == f'attachment; filename="invoiceflow-register-{today}.pdf"'
    )
    assert res_pdf.content.startswith(b"%PDF")
    assert len(res_pdf.content) > 500


def test_invalid_format_and_status_return_400(client):
    bad_fmt = client.get("/api/exports/register", params={"format": "csv"})
    assert bad_fmt.status_code == 400
    assert bad_fmt.json() == {
        "detail": "Unsupported export format: expected json or pdf"
    }

    bad_status = client.get("/api/exports/register", params={"status": "unknown_state"})
    assert bad_status.status_code == 400
    detail = bad_status.json()["detail"]
    for allowed in (
        InvoiceStatus.PAID.value,
        InvoiceStatus.NEEDS_REVIEW.value,
        InvoiceStatus.AWAITING_APPROVAL.value,
    ):
        assert allowed in detail


def test_three_invoices_filters_determinism_and_primary_rule(client):
    base_time = datetime(2026, 6, 1, 10, 0, 0)
    with SessionLocal() as db:
        db.execute(delete(AuditLog))
        db.execute(delete(Invoice))
        db.commit()

        inv_paid = Invoice(
            id="inv-1",
            invoice_number="INV-1001",
            vendor_name="Northwind Freight Co",
            amount=Decimal("450.5"),
            currency="USD",
            status=InvoiceStatus.PAID.value,
            confidence_score=0.96,
            created_at=base_time,
        )
        inv_review = Invoice(
            id="inv-2",
            invoice_number="INV-1002",
            vendor_name="Apex & Sons Logistics",
            amount=Decimal("1200"),
            currency="USD",
            status=InvoiceStatus.NEEDS_REVIEW.value,
            confidence_score=0.71,
            created_at=base_time + timedelta(minutes=5),
        )
        inv_approval = Invoice(
            id="inv-3",
            invoice_number="INV-1003",
            vendor_name="Northwind Freight Co",
            amount=Decimal("3250.25"),
            currency="EUR",
            status=InvoiceStatus.AWAITING_APPROVAL.value,
            confidence_score=0.88,
            created_at=base_time + timedelta(minutes=10),
        )
        db.add_all([inv_approval, inv_review, inv_paid])
        db.flush()

        # Paid invoice has a full trail; last entry has rule_fired=None so
        # primary_rule must pick "auto_approve_threshold" (last non-null rule).
        db.add_all(
            [
                AuditLog(
                    id="log-1",
                    invoice_id="inv-1",
                    agent_name="intake",
                    action="classify_document",
                    reasoning="Classified as standard vendor invoice.",
                    rule_fired="document_invoice",
                    confidence=0.99,
                    duration_ms=12,
                    created_at=base_time + timedelta(seconds=1),
                ),
                AuditLog(
                    id="log-2",
                    invoice_id="inv-1",
                    agent_name="extraction",
                    action="extract_fields",
                    reasoning="Extracted line items and PO reference.",
                    rule_fired=None,
                    confidence=0.95,
                    duration_ms=45,
                    created_at=base_time + timedelta(seconds=2),
                ),
                AuditLog(
                    id="log-3",
                    invoice_id="inv-1",
                    agent_name="validation",
                    action="po_match",
                    reasoning="Matched PO-1042 within tolerance.",
                    rule_fired="po_match",
                    confidence=0.97,
                    duration_ms=18,
                    created_at=base_time + timedelta(seconds=3),
                ),
                AuditLog(
                    id="log-4",
                    invoice_id="inv-1",
                    agent_name="approval",
                    action="route_approval",
                    reasoning="Established vendor under auto-approval threshold.",
                    rule_fired="auto_approve_threshold",
                    confidence=0.96,
                    duration_ms=9,
                    created_at=base_time + timedelta(seconds=4),
                ),
                AuditLog(
                    id="log-5",
                    invoice_id="inv-1",
                    agent_name="orchestrator",
                    action="finalize",
                    reasoning="Payment settled.",
                    rule_fired=None,
                    confidence=1.0,
                    duration_ms=4,
                    created_at=base_time + timedelta(seconds=5),
                ),
                AuditLog(
                    id="log-6",
                    invoice_id="inv-2",
                    agent_name="validation",
                    action="duplicate_check",
                    reasoning="Potential duplicate <invoice> & amount match.",
                    rule_fired="duplicate_detected",
                    confidence=0.71,
                    duration_ms=22,
                    created_at=base_time + timedelta(minutes=5, seconds=1),
                ),
                # inv-3 intentionally has only a null-rule audit entry
                AuditLog(
                    id="log-7",
                    invoice_id="inv-3",
                    agent_name="extraction",
                    action="extract_fields",
                    reasoning="Extracted header fields.",
                    rule_fired=None,
                    confidence=0.88,
                    duration_ms=30,
                    created_at=base_time + timedelta(minutes=10, seconds=1),
                ),
            ]
        )
        db.commit()

    # 1. Full export & deterministic ordering across two calls
    res1 = client.get("/api/exports/register")
    res2 = client.get("/api/exports/register/")
    assert res1.status_code == 200
    assert res2.status_code == 200
    p1 = res1.json()
    p2 = res2.json()

    assert p1["totals"] == {
        "invoice_count": 3,
        "total_amount": "4900.75",
        "by_status": {
            "awaiting_approval": 1,
            "needs_review": 1,
            "paid": 1,
        },
        "by_currency": {
            "EUR": "3250.25",
            "USD": "1650.50",
        },
    }
    assert [inv["invoice_number"] for inv in p1["invoices"]] == [
        "INV-1001",
        "INV-1002",
        "INV-1003",
    ]
    assert p1["invoices"] == p2["invoices"]
    assert p1["rules_fired"] == p2["rules_fired"]
    assert p1["agents"] == p2["agents"]

    # Amounts must all be two-decimal strings (never floats)
    money_re = re.compile(r"^\d+\.\d{2}$")
    assert isinstance(p1["totals"]["total_amount"], str)
    assert money_re.match(p1["totals"]["total_amount"])
    for ccy_val in p1["totals"]["by_currency"].values():
        assert isinstance(ccy_val, str) and money_re.match(ccy_val)
    for inv in p1["invoices"]:
        assert isinstance(inv["amount"], str) and money_re.match(inv["amount"])

    # primary_rule picks the last non-null rule_fired, or None when absent
    paid_row, review_row, approval_row = p1["invoices"]
    assert paid_row["primary_rule"] == "auto_approve_threshold"
    assert paid_row["audit_entry_count"] == 5
    assert paid_row["audit_actions"] == [
        "classify_document",
        "extract_fields",
        "po_match",
        "route_approval",
        "finalize",
    ]
    assert [d["action"] for d in paid_row["decision_trail"]] == paid_row["audit_actions"]
    assert review_row["primary_rule"] == "duplicate_detected"
    assert approval_row["primary_rule"] is None

    # Portfolio-wide counts
    assert {r["rule"]: r["count"] for r in p1["rules_fired"]} == {
        "document_invoice": 1,
        "po_match": 1,
        "auto_approve_threshold": 1,
        "duplicate_detected": 1,
    }
    assert {a["agent"]: a["count"] for a in p1["agents"]} == {
        "extraction": 2,
        "validation": 2,
        "intake": 1,
        "approval": 1,
        "orchestrator": 1,
    }

    # 2. Status filter
    res_status = client.get("/api/exports/register", params={"status": "needs_review"})
    assert res_status.status_code == 200
    ps = res_status.json()
    assert ps["filters"] == {"status": "needs_review", "vendor": None}
    assert ps["totals"]["invoice_count"] == 1
    assert ps["totals"]["total_amount"] == "1200.00"
    assert [i["invoice_number"] for i in ps["invoices"]] == ["INV-1002"]
    assert ps["rules_fired"] == [{"rule": "duplicate_detected", "count": 1}]

    # 3. Vendor filter using URL-encoded name with spaces
    res_vendor = client.get(
        "/api/exports/register?format=json&vendor=Northwind%20Freight%20Co"
    )
    assert res_vendor.status_code == 200
    pv = res_vendor.json()
    assert pv["filters"] == {"status": None, "vendor": "Northwind Freight Co"}
    assert pv["totals"]["invoice_count"] == 2
    assert pv["totals"]["total_amount"] == "3700.75"
    assert [i["invoice_number"] for i in pv["invoices"]] == ["INV-1001", "INV-1003"]

    # 4. PDF rendering with special XML characters in vendor/reasoning
    res_pdf = client.get("/api/exports/register?format=pdf")
    assert res_pdf.status_code == 200
    assert res_pdf.headers["content-type"] == "application/pdf"
    assert res_pdf.content.startswith(b"%PDF")
    assert len(res_pdf.content) > 500
