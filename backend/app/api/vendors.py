"""Vendor view: what the system knows about each supplier.

The approval agent forces manual verification for vendors with no history, so the
vendor table is the other half of that story — it shows exactly which suppliers are
established and which are new.
"""
from collections import Counter, defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import require_level
from app.database import get_db
from app.models import AuditLog, Invoice, InvoiceStatus

router = APIRouter()

_SETTLED_STATUSES = frozenset(
    {
        InvoiceStatus.PAYMENT_SCHEDULED.value,
        InvoiceStatus.PAID.value,
    }
)
_HELD_STATUSES = frozenset(
    {
        InvoiceStatus.NEEDS_REVIEW.value,
        InvoiceStatus.AWAITING_APPROVAL.value,
    }
)


def _summarize_vendor(
    vendor_name: str,
    invoices: list[Invoice],
    audit_rows: list[AuditLog],
) -> tuple[dict, float]:
    """Derive summary metrics and held_amount for a vendor from its invoices and audit rows."""
    invoice_count = len(invoices)
    settled = [inv for inv in invoices if inv.status in _SETTLED_STATUSES]
    held = [inv for inv in invoices if inv.status in _HELD_STATUSES]
    rejected_count = sum(
        1 for inv in invoices if inv.status == InvoiceStatus.REJECTED.value
    )

    total_dec = sum(
        (Decimal(str(inv.amount or 0)) for inv in invoices), Decimal("0")
    )
    settled_dec = sum(
        (Decimal(str(inv.amount or 0)) for inv in settled), Decimal("0")
    )
    held_dec = sum(
        (Decimal(str(inv.amount or 0)) for inv in held), Decimal("0")
    )

    confs = [
        float(inv.confidence_score)
        for inv in invoices
        if inv.confidence_score is not None
    ]
    created_at_values = [
        inv.created_at for inv in invoices if inv.created_at is not None
    ]

    settled_count = len(settled)
    newest_audit = audit_rows[-1] if audit_rows else None
    last_decision = (
        {
            "rule": newest_audit.rule_fired,
            "decided_at": newest_audit.created_at.isoformat()
            if newest_audit.created_at
            else None,
        }
        if newest_audit is not None
        else None
    )

    summary = {
        "vendor_name": vendor_name,
        "invoice_count": invoice_count,
        "settled_count": settled_count,
        "total_amount": float(total_dec),
        "settled_amount": float(settled_dec),
        "held_count": len(held),
        "rejected_count": rejected_count,
        "avg_amount": round(float(total_dec / invoice_count), 2)
        if invoice_count
        else 0.0,
        "avg_confidence": round(sum(confs) / len(confs), 3) if confs else None,
        "first_seen": min(created_at_values).isoformat()
        if created_at_values
        else None,
        "last_seen": max(created_at_values).isoformat()
        if created_at_values
        else None,
        "has_history": settled_count > 0,
        "status": "established" if settled_count >= 1 else "new",
        "last_decision": last_decision,
    }
    return summary, float(held_dec)


# Alias without the trailing slash: dev reverse proxies normalise it away.
@router.get("", dependencies=[Depends(require_level(0))])
@router.get("/", dependencies=[Depends(require_level(0))])
def list_vendors(db: Session = Depends(get_db)) -> list[dict]:
    invoices = list(
        db.execute(
            select(Invoice)
            .where(Invoice.vendor_name.is_not(None), Invoice.vendor_name != "")
            .order_by(Invoice.created_at.desc(), Invoice.id.desc())
        ).scalars()
    )
    if not invoices:
        return []

    by_vendor: dict[str, list[Invoice]] = defaultdict(list)
    vendor_by_invoice_id: dict[str, str] = {}
    for inv in invoices:
        by_vendor[inv.vendor_name].append(inv)
        vendor_by_invoice_id[inv.id] = inv.vendor_name

    audit_rows = list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.invoice_id.in_(vendor_by_invoice_id.keys()))
            .order_by(AuditLog.created_at.asc())
        ).scalars()
    )
    audits_by_vendor: dict[str, list[AuditLog]] = defaultdict(list)
    for row in audit_rows:
        vendor = vendor_by_invoice_id.get(row.invoice_id)
        if vendor is not None:
            audits_by_vendor[vendor].append(row)

    summaries = [
        _summarize_vendor(vendor, invs, audits_by_vendor.get(vendor, []))[0]
        for vendor, invs in by_vendor.items()
    ]
    summaries.sort(key=lambda s: (-s["total_amount"], s["vendor_name"].lower()))
    return summaries


@router.get("/{vendor_name}", dependencies=[Depends(require_level(0))])
@router.get("/{vendor_name}/", dependencies=[Depends(require_level(0))])
def get_vendor(vendor_name: str, db: Session = Depends(get_db)) -> dict:
    invoices = (
        list(
            db.execute(
                select(Invoice)
                .where(Invoice.vendor_name == vendor_name)
                .order_by(Invoice.created_at.desc(), Invoice.id.desc())
            ).scalars()
        )
        if vendor_name.strip()
        else []
    )
    if not invoices:
        raise HTTPException(
            status_code=404, detail="No invoices recorded for this vendor"
        )

    invoice_ids = [inv.id for inv in invoices]
    audit_rows = list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.invoice_id.in_(invoice_ids))
            .order_by(AuditLog.created_at.asc())
        ).scalars()
    )
    audits_by_invoice: dict[str, list[AuditLog]] = defaultdict(list)
    for row in audit_rows:
        audits_by_invoice[row.invoice_id].append(row)

    summary, held_amount = _summarize_vendor(vendor_name, invoices, audit_rows)

    invoice_items = []
    for inv in invoices:
        inv_audits = audits_by_invoice.get(inv.id, [])
        primary_rule = next(
            (a.rule_fired for a in reversed(inv_audits) if a.rule_fired), None
        )
        invoice_items.append(
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "amount": float(inv.amount or 0),
                "status": inv.status,
                "confidence": float(inv.confidence_score)
                if inv.confidence_score is not None
                else None,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
                "primary_rule": primary_rule,
            }
        )

    counts: Counter[str] = Counter(
        row.rule_fired for row in audit_rows if row.rule_fired is not None
    )
    rule_counts = [
        {"rule": rule, "count": count}
        for rule, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    settled_count = summary["settled_count"]
    if settled_count == 0:
        verification = {
            "required": True,
            "reason": "No settled invoices on record for this vendor; manual verification is required before payment.",
        }
    else:
        noun = "invoice" if settled_count == 1 else "invoices"
        verification = {
            "required": False,
            "reason": f"Vendor has {settled_count} settled {noun} on record; prior payment history is established.",
        }

    return {
        **summary,
        "invoices": invoice_items,
        "rule_counts": rule_counts,
        "verification": verification,
        "totals": {
            "invoice_count": summary["invoice_count"],
            "total_amount": summary["total_amount"],
            "settled_amount": summary["settled_amount"],
            "held_amount": held_amount,
        },
    }
