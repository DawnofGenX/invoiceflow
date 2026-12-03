"""Vendor profile endpoint tests: list metrics, derived detail profile, 404, auth."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.database import SessionLocal
from app.models import AuditLog, Invoice, InvoiceStatus


def test_vendor_established_profile_and_list_fields(client):
    t0 = datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=5)
    with SessionLocal() as db:
        inv1 = Invoice(
            invoice_number="INV-EST-001",
            vendor_name="Northwind Timber Co",
            amount=Decimal("400.00"),
            status=InvoiceStatus.PAID.value,
            confidence_score=0.92,
            created_at=t0,
        )
        inv2 = Invoice(
            invoice_number="INV-EST-002",
            vendor_name="Northwind Timber Co",
            amount=Decimal("600.00"),
            status=InvoiceStatus.PAYMENT_SCHEDULED.value,
            confidence_score=0.88,
            created_at=t1,
        )
        db.add_all([inv1, inv2])
        db.flush()
        db.add_all(
            [
                AuditLog(
                    invoice_id=inv1.id,
                    agent_name="validation",
                    action="po_match",
                    reasoning="PO matched.",
                    rule_fired="po_match",
                    confidence=0.95,
                    created_at=t0 + timedelta(seconds=10),
                ),
                AuditLog(
                    invoice_id=inv1.id,
                    agent_name="orchestrator",
                    action="finalize",
                    reasoning="Auto-approved.",
                    rule_fired="auto_approve",
                    confidence=1.0,
                    created_at=t0 + timedelta(seconds=20),
                ),
                AuditLog(
                    invoice_id=inv2.id,
                    agent_name="approval",
                    action="route_approval",
                    reasoning="Routed to manager.",
                    rule_fired="manager",
                    confidence=0.90,
                    created_at=t1 + timedelta(seconds=10),
                ),
                AuditLog(
                    invoice_id=inv2.id,
                    agent_name="manager",
                    action="approval_decision",
                    reasoning="Approved by manager.",
                    rule_fired="human_approval",
                    confidence=1.0,
                    created_at=t1 + timedelta(seconds=30),
                ),
                AuditLog(
                    invoice_id=inv2.id,
                    agent_name="extraction",
                    action="note",
                    reasoning="Post-note without rule.",
                    rule_fired=None,
                    confidence=1.0,
                    created_at=t1 + timedelta(seconds=20),
                ),
            ]
        )
        db.commit()

    list_res = client.get("/api/vendors/")
    assert list_res.status_code == 200
    row = next(r for r in list_res.json() if r["vendor_name"] == "Northwind Timber Co")
    assert row["invoice_count"] == 2
    assert row["settled_count"] == 2
    assert row["settled_amount"] == 1000.0
    assert row["held_count"] == 0
    assert row["rejected_count"] == 0
    assert row["total_amount"] == 1000.0
    assert row["avg_amount"] == 500.0
    assert row["avg_confidence"] == 0.9
    assert row["has_history"] is True
    assert row["status"] == "established"
    assert row["first_seen"].startswith("2026-01-10T09:00:00")
    assert row["last_seen"].startswith("2026-01-15T09:00:00")
    assert row["last_decision"]["rule"] == "human_approval"
    assert row["last_decision"]["decided_at"].startswith("2026-01-15T09:00:30")

    detail_res = client.get("/api/vendors/Northwind%20Timber%20Co")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["status"] == "established"
    assert detail["verification"]["required"] is False
    assert isinstance(detail["verification"]["reason"], str)
    assert detail["verification"]["reason"].strip()
    assert detail["totals"] == {
        "invoice_count": 2,
        "total_amount": 1000.0,
        "settled_amount": 1000.0,
        "held_amount": 0.0,
    }
    assert [inv["invoice_number"] for inv in detail["invoices"]] == [
        "INV-EST-002",
        "INV-EST-001",
    ]
    assert detail["invoices"][0]["primary_rule"] == "human_approval"
    assert detail["invoices"][1]["primary_rule"] == "auto_approve"
    assert {r["rule"]: r["count"] for r in detail["rule_counts"]} == {
        "po_match": 1,
        "auto_approve": 1,
        "manager": 1,
        "human_approval": 1,
    }

    # Trailing slash alias for the dev proxy
    slash_res = client.get("/api/vendors/Northwind%20Timber%20Co/")
    assert slash_res.status_code == 200
    assert slash_res.json()["vendor_name"] == "Northwind Timber Co"


def test_vendor_new_requires_verification(client):
    t0 = datetime(2026, 2, 1, 14, 0, tzinfo=timezone.utc)
    with SessionLocal() as db:
        inv = Invoice(
            invoice_number="INV-NEW-001",
            vendor_name="Vanguard Robotics",
            amount=Decimal("275.50"),
            status=InvoiceStatus.NEEDS_REVIEW.value,
            confidence_score=0.74,
            created_at=t0,
        )
        db.add(inv)
        db.flush()
        db.add(
            AuditLog(
                invoice_id=inv.id,
                agent_name="orchestrator",
                action="finalize",
                reasoning="Flagged for review.",
                rule_fired="validation_failed",
                confidence=1.0,
                created_at=t0 + timedelta(seconds=5),
            )
        )
        db.commit()

    res = client.get("/api/vendors/Vanguard%20Robotics")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "new"
    assert data["has_history"] is False
    assert data["settled_count"] == 0
    assert data["settled_amount"] == 0.0
    assert data["held_count"] == 1
    assert data["verification"]["required"] is True
    assert "verification" in data["verification"]["reason"].lower()
    assert data["totals"] == {
        "invoice_count": 1,
        "total_amount": 275.5,
        "settled_amount": 0.0,
        "held_amount": 275.5,
    }


def test_vendor_settled_amount_excludes_non_settled_statuses(client):
    base = datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc)
    with SessionLocal() as db:
        rows = [
            Invoice(
                invoice_number="INV-MIX-1",
                vendor_name="Meridian Freight",
                amount=Decimal("100.00"),
                status=InvoiceStatus.PAID.value,
                created_at=base,
            ),
            Invoice(
                invoice_number="INV-MIX-2",
                vendor_name="Meridian Freight",
                amount=Decimal("250.00"),
                status=InvoiceStatus.PAYMENT_SCHEDULED.value,
                created_at=base + timedelta(hours=1),
            ),
            Invoice(
                invoice_number="INV-MIX-3",
                vendor_name="Meridian Freight",
                amount=Decimal("900.00"),
                status=InvoiceStatus.NEEDS_REVIEW.value,
                created_at=base + timedelta(hours=2),
            ),
            Invoice(
                invoice_number="INV-MIX-4",
                vendor_name="Meridian Freight",
                amount=Decimal("500.00"),
                status=InvoiceStatus.AWAITING_APPROVAL.value,
                created_at=base + timedelta(hours=3),
            ),
            Invoice(
                invoice_number="INV-MIX-5",
                vendor_name="Meridian Freight",
                amount=Decimal("1500.00"),
                status=InvoiceStatus.REJECTED.value,
                created_at=base + timedelta(hours=4),
            ),
        ]
        db.add_all(rows)
        db.commit()

    res = client.get("/api/vendors/Meridian%20Freight")
    assert res.status_code == 200
    data = res.json()
    assert data["invoice_count"] == 5
    assert data["settled_count"] == 2
    assert data["settled_amount"] == 350.0
    assert data["held_count"] == 2
    assert data["rejected_count"] == 1
    assert data["total_amount"] == 3250.0
    assert data["avg_amount"] == 650.0
    assert data["totals"] == {
        "invoice_count": 5,
        "total_amount": 3250.0,
        "settled_amount": 350.0,
        "held_amount": 1400.0,
    }


def test_vendor_unknown_returns_404(client):
    res = client.get("/api/vendors/Nonexistent%20Supplier")
    assert res.status_code == 404
    assert res.json() == {"detail": "No invoices recorded for this vendor"}

    slash_res = client.get("/api/vendors/Nonexistent%20Supplier/")
    assert slash_res.status_code == 404
    assert slash_res.json() == {"detail": "No invoices recorded for this vendor"}


def test_vendor_endpoints_require_auth(anon_client):
    for path in ["/api/vendors/", "/api/vendors/Acme%20Industrial%20Supply"]:
        res = anon_client.get(path)
        assert res.status_code == 401
        assert res.json() == {"detail": "Not authenticated"}
