"""Single source of truth for invoice automation metrics."""
from sqlalchemy import case, exists, func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Invoice, InvoiceStatus

AUTOMATION_DEFINITION = "Automated = settled without a human signature."

_SETTLED_STATUSES = (
    InvoiceStatus.APPROVED.value,
    InvoiceStatus.PAYMENT_SCHEDULED.value,
    InvoiceStatus.PAID.value,
)
_HELD_STATUSES = (
    InvoiceStatus.AWAITING_APPROVAL.value,
    InvoiceStatus.NEEDS_REVIEW.value,
)


def automation_counts(db: Session) -> dict:
    """Return the single definition of automated settlement used by every surface."""
    has_human_signature = exists(
        select(AuditLog.id).where(
            AuditLog.invoice_id == Invoice.id,
            AuditLog.agent_name == "human",
            AuditLog.action.in_(("approval_signature", "exception_override")),
        )
    )
    is_settled = Invoice.status.in_(_SETTLED_STATUSES)

    row = db.execute(
        select(
            func.count(Invoice.id).label("total_invoices"),
            func.coalesce(func.sum(case((is_settled, 1), else_=0)), 0).label("settled"),
            func.coalesce(
                func.sum(case((is_settled & ~has_human_signature, 1), else_=0)), 0
            ).label("automated"),
            func.coalesce(
                func.sum(case((is_settled & has_human_signature, 1), else_=0)), 0
            ).label("human_signed"),
            func.coalesce(
                func.sum(case((Invoice.status.in_(_HELD_STATUSES), 1), else_=0)), 0
            ).label("held"),
            func.coalesce(
                func.sum(
                    case((Invoice.status == InvoiceStatus.REJECTED.value, 1), else_=0)
                ),
                0,
            ).label("rejected"),
        )
    ).one()

    total_invoices = int(row.total_invoices or 0)
    settled = int(row.settled or 0)
    automated = int(row.automated or 0)
    human_signed = int(row.human_signed or 0)
    held = int(row.held or 0)
    rejected = int(row.rejected or 0)

    return {
        "total_invoices": total_invoices,
        "settled": settled,
        "automated": automated,
        "human_signed": human_signed,
        "held": held,
        "rejected": rejected,
        "automation_rate": round(automated / total_invoices, 3)
        if total_invoices
        else 0.0,
        "definition": AUTOMATION_DEFINITION,
    }
