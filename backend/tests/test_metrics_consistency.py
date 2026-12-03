"""Consistency tests for the single definition of automation metrics."""
from __future__ import annotations

from decimal import Decimal

from app.api.audit import audit_summary
from app.api.dashboard import dashboard
from app.database import SessionLocal
from app.models import AuditLog, Invoice, InvoiceStatus
from app.services.metrics import AUTOMATION_DEFINITION, automation_counts


def _add_invoice(
    db,
    *,
    invoice_number: str,
    status: str,
    amount: str = "450.00",
) -> Invoice:
    inv = Invoice(
        invoice_number=invoice_number,
        vendor_name="Acme Industrial Supply",
        amount=Decimal(amount),
        status=status,
    )
    db.add(inv)
    db.flush()
    return inv


def _add_audit(
    db,
    *,
    invoice_id: str,
    agent_name: str,
    action: str,
    rule_fired: str | None = None,
) -> None:
    db.add(
        AuditLog(
            invoice_id=invoice_id,
            agent_name=agent_name,
            action=action,
            reasoning=f"{agent_name} performed {action}",
            rule_fired=rule_fired,
            confidence=0.95,
            duration_ms=10,
        )
    )


def test_automation_counts_empty_db(anon_client):
    with SessionLocal() as db:
        counts = automation_counts(db)
        assert counts == {
            "total_invoices": 0,
            "settled": 0,
            "automated": 0,
            "human_signed": 0,
            "held": 0,
            "rejected": 0,
            "automation_rate": 0.0,
            "definition": AUTOMATION_DEFINITION,
        }


def test_http_endpoints_stay_in_sync_after_human_approval(client):
    from pathlib import Path

    samples = Path(__file__).resolve().parent.parent / "demo-data" / "sample_invoices"
    for fname in ("sample-clean.pdf", "sample-new-vendor.pdf"):
        res = client.post(
            "/api/invoices/upload",
            files={"file": (fname, (samples / fname).read_bytes(), "application/pdf")},
        )
        assert res.status_code == 201, res.text

    queue = client.get("/api/approvals/").json()
    assert len(queue) >= 1
    decide = client.post(
        f"/api/approvals/{queue[0]['id']}/decide",
        json={"decision": "approve", "comment": "verified"},
    )
    assert decide.status_code == 200, decide.text
    assert decide.json()["invoice_status"] == "payment_scheduled"

    dash = client.get("/api/dashboard/").json()
    audit = client.get("/api/audit/summary").json()

    assert dash["auto_approved"] == audit["automated_invoices"]
    assert dash["automation_rate"] == audit["automation_rate"]
    assert dash["automation_definition"] == AUTOMATION_DEFINITION
    assert audit["automation_definition"] == AUTOMATION_DEFINITION
    assert dash["human_signed"] >= 1
    assert dash["total_invoices"] == audit["total_invoices"]


def test_five_invoice_cohort_exact_counts_and_endpoint_parity(anon_client):
    with SessionLocal() as db:
        # 1. Automated settlement with agent audit rows only.
        auto_inv = _add_invoice(
            db,
            invoice_number="INV-AUTO-1",
            status=InvoiceStatus.PAYMENT_SCHEDULED.value,
            amount="450.00",
        )
        _add_audit(db, invoice_id=auto_inv.id, agent_name="extraction", action="extract")
        _add_audit(db, invoice_id=auto_inv.id, agent_name="validation", action="validate")
        _add_audit(
            db,
            invoice_id=auto_inv.id,
            agent_name="approval",
            action="route_approval",
            rule_fired="manager",
        )
        _add_audit(
            db,
            invoice_id=auto_inv.id,
            agent_name="orchestrator",
            action="schedule_payment",
        )

        # 2. Single human approval_signature -> settled.
        human_inv = _add_invoice(
            db,
            invoice_number="INV-HUMAN-1",
            status=InvoiceStatus.PAYMENT_SCHEDULED.value,
            amount="1500.00",
        )
        _add_audit(
            db,
            invoice_id=human_inv.id,
            agent_name="human",
            action="approval_signature",
            rule_fired="human_approval",
        )

        # 3. Dual-approved -> two human approval_signature rows.
        dual_inv = _add_invoice(
            db,
            invoice_number="INV-DUAL-1",
            status=InvoiceStatus.PAID.value,
            amount="12000.00",
        )
        _add_audit(
            db,
            invoice_id=dual_inv.id,
            agent_name="human",
            action="approval_signature",
            rule_fired="dual_signature_partial",
        )
        _add_audit(
            db,
            invoice_id=dual_inv.id,
            agent_name="human",
            action="approval_signature",
            rule_fired="dual_signature_partial",
        )
        _add_audit(
            db,
            invoice_id=dual_inv.id,
            agent_name="human",
            action="approve",
            rule_fired="dual_approval",
        )

        # 4. Held invoice.
        _add_invoice(
            db,
            invoice_number="INV-HELD-1",
            status=InvoiceStatus.AWAITING_APPROVAL.value,
            amount="2200.00",
        )

        # 5. Rejected invoice (with human_rejection signature — must stay rejected, not human_signed).
        rej_inv = _add_invoice(
            db,
            invoice_number="INV-REJ-1",
            status=InvoiceStatus.REJECTED.value,
            amount="900.00",
        )
        _add_audit(
            db,
            invoice_id=rej_inv.id,
            agent_name="human",
            action="approval_signature",
            rule_fired="human_rejection",
        )

        db.commit()

        counts = automation_counts(db)
        assert counts["total_invoices"] == 5
        assert counts["settled"] == 3
        assert counts["automated"] == 1
        assert counts["human_signed"] == 2
        assert counts["held"] == 1
        assert counts["rejected"] == 1
        assert counts["automation_rate"] == 0.2
        assert counts["definition"] == AUTOMATION_DEFINITION

        dash = dashboard(db=db)
        audit = audit_summary(db=db)

        assert dash.total_invoices == counts["total_invoices"]
        assert dash.auto_approved == counts["automated"] == 1
        assert dash.human_signed == counts["human_signed"] == 2
        assert dash.automation_rate == counts["automation_rate"] == 0.2
        assert dash.automation_definition == AUTOMATION_DEFINITION

        assert audit["total_invoices"] == counts["total_invoices"]
        assert audit["automated_invoices"] == counts["automated"] == 1
        assert audit["human_review_invoices"] == counts["held"] == 1
        assert audit["automation_rate"] == counts["automation_rate"] == 0.2
        assert audit["automation_definition"] == AUTOMATION_DEFINITION


def test_agent_and_non_signature_human_logs_do_not_disqualify_automated(anon_client):
    with SessionLocal() as db:
        inv_agents = _add_invoice(
            db,
            invoice_number="INV-AGENTS-ONLY",
            status=InvoiceStatus.APPROVED.value,
        )
        _add_audit(db, invoice_id=inv_agents.id, agent_name="extraction", action="extract")
        _add_audit(db, invoice_id=inv_agents.id, agent_name="validation", action="validate")
        _add_audit(db, invoice_id=inv_agents.id, agent_name="orchestrator", action="complete")

        # Non-signature action even with agent_name == "human" must not disqualify.
        inv_human_other = _add_invoice(
            db,
            invoice_number="INV-HUMAN-NOTE",
            status=InvoiceStatus.PAYMENT_SCHEDULED.value,
        )
        _add_audit(db, invoice_id=inv_human_other.id, agent_name="human", action="comment")

        # Non-human agent even with action == "approval_signature" must not disqualify.
        inv_agent_sig = _add_invoice(
            db,
            invoice_number="INV-AGENT-SIG",
            status=InvoiceStatus.PAID.value,
        )
        _add_audit(
            db,
            invoice_id=inv_agent_sig.id,
            agent_name="orchestrator",
            action="approval_signature",
        )

        db.commit()

        counts = automation_counts(db)
        assert counts["total_invoices"] == 3
        assert counts["settled"] == 3
        assert counts["automated"] == 3
        assert counts["human_signed"] == 0
        assert counts["automation_rate"] == 1.0
