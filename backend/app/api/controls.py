"""Read-only reference ledger endpoints: Purchase Orders and Active Control Rules."""
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.approval import _ensure_rules, _rule_token
from app.agents.validation import _CENT
from app.auth.deps import require_level
from app.database import get_db
from app.models import Invoice, InvoiceStatus, PurchaseOrder
from app.services.po_matcher import (
    PO_PRICE_TOLERANCE,
    SELF_CONSISTENCY_FLOOR,
    SELF_CONSISTENCY_REL,
)

po_router = APIRouter()
rules_router = APIRouter()

_SETTLED_STATUSES = frozenset(
    {
        InvoiceStatus.APPROVED.value,
        InvoiceStatus.PAYMENT_SCHEDULED.value,
        InvoiceStatus.PAID.value,
    }
)


def _serialize_po(po: PurchaseOrder, linked: list[Invoice]) -> dict:
    settled_billed = sum(
        (Decimal(str(inv.amount or 0)) for inv in linked if inv.status in _SETTLED_STATUSES),
        Decimal("0"),
    )
    return {
        "id": po.id,
        "po_number": po.po_number,
        "vendor_name": po.vendor_name,
        "total_amount": float(po.total_amount),
        "status": po.status,
        "created_at": po.created_at.isoformat() if po.created_at else None,
        "linked_invoice_count": len(linked),
        "settled_billed_amount": float(settled_billed),
        "line_items": [
            {
                "id": li.id,
                "description": li.description,
                "quantity": float(li.quantity),
                "unit_price": float(li.unit_price),
                "total": float(li.total),
            }
            for li in po.line_items
        ],
    }


@po_router.get("", dependencies=[Depends(require_level(0))])
@po_router.get("/", dependencies=[Depends(require_level(0))])
def list_purchase_orders(db: Session = Depends(get_db)) -> list[dict]:
    pos = list(
        db.execute(select(PurchaseOrder).order_by(PurchaseOrder.po_number.asc())).scalars()
    )
    if not pos:
        return []
    po_numbers = [p.po_number for p in pos]
    linked_map: dict[str, list[Invoice]] = defaultdict(list)
    for inv in db.execute(
        select(Invoice).where(Invoice.po_number.in_(po_numbers))
    ).scalars():
        if inv.po_number:
            linked_map[inv.po_number].append(inv)
    return [_serialize_po(po, linked_map.get(po.po_number, [])) for po in pos]


@po_router.get("/{po_number}", dependencies=[Depends(require_level(0))])
@po_router.get("/{po_number}/", dependencies=[Depends(require_level(0))])
def get_purchase_order(po_number: str, db: Session = Depends(get_db)) -> dict:
    po = db.execute(
        select(PurchaseOrder).where(PurchaseOrder.po_number == po_number)
    ).scalar_one_or_none()
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    linked = list(
        db.execute(
            select(Invoice)
            .where(Invoice.po_number == po.po_number)
            .order_by(Invoice.created_at.desc())
        ).scalars()
    )
    data = _serialize_po(po, linked)
    data["invoices"] = [
        {
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "vendor_name": inv.vendor_name,
            "amount": float(inv.amount or 0),
            "currency": inv.currency or "USD",
            "status": inv.status,
            "created_at": inv.created_at.isoformat() if inv.created_at else None,
        }
        for inv in linked
    ]
    return data


@rules_router.get("/rules", dependencies=[Depends(require_level(0))])
@rules_router.get("/rules/", dependencies=[Depends(require_level(0))])
def get_control_rules(db: Session = Depends(get_db)) -> dict:
    rules = _ensure_rules(db)
    db.commit()
    return {
        "approval_rules": [
            {
                "id": r.id,
                "name": r.name,
                "rule_token": _rule_token(r.name),
                "min_amount": float(r.min_amount),
                "max_amount": float(r.max_amount) if r.max_amount is not None else None,
                "approver_role": r.approver_role,
                "required_signatures": (
                    2
                    if r.approver_role == "dual"
                    else (0 if r.approver_role == "auto" else 1)
                ),
                "priority": r.priority,
            }
            for r in rules
        ],
        "validation_controls": [
            {
                "order": 1,
                "check": "po_match",
                "title": "Purchase order match",
                "pass_rule": "po_match",
                "fail_rule": "po_mismatch",
                "severity": "high",
                "tolerance": "Fuzzy PO number match >= 0.80",
            },
            {
                "order": 2,
                "check": "line_item_compare",
                "title": "Line-item comparison & self-consistency",
                "pass_rule": "line_items_match",
                "fail_rule": "line_item_mismatch",
                "severity": "high",
                "tolerance": (
                    f"Line math <= {float(SELF_CONSISTENCY_REL) * 100:.1f}% "
                    f"(min ${float(SELF_CONSISTENCY_FLOOR):.2f}); "
                    f"PO price drift <= {float(PO_PRICE_TOLERANCE) * 100:.0f}%"
                ),
            },
            {
                "order": 3,
                "check": "invoice_identity",
                "title": "Document identity",
                "pass_rule": None,
                "fail_rule": "invoice_identity_missing",
                "severity": "block",
                "tolerance": "Invoice number and positive payable total required",
            },
            {
                "order": 4,
                "check": "duplicate_check",
                "title": "Duplicate detection",
                "pass_rule": None,
                "fail_rule": "duplicate_detected",
                "severity": "block",
                "tolerance": "Exact invoice number or same-vendor + amount match",
            },
            {
                "order": 5,
                "check": "amount_verification",
                "title": "Line-sum & tax reconciliation",
                "pass_rule": None,
                "fail_rule": "line_sum_mismatch / tax_not_applied_to_total",
                "severity": "high",
                "tolerance": f"Arithmetic tolerance <= ${float(_CENT):.2f}",
            },
            {
                "order": 6,
                "check": "anomaly_check",
                "title": "Anomaly & new-vendor check",
                "pass_rule": None,
                "fail_rule": "new_vendor / amount_3x_average",
                "severity": "info / high",
                "tolerance": "New vendor (0 settled invoices) -> manager+; > 3.0x vendor avg -> hold",
            },
        ],
        "tolerances": {
            "po_price_tolerance_pct": float(PO_PRICE_TOLERANCE) * 100.0,
            "self_consistency_rel_pct": float(SELF_CONSISTENCY_REL) * 100.0,
            "self_consistency_floor_usd": float(SELF_CONSISTENCY_FLOOR),
            "tax_tolerance_usd": float(_CENT),
            "vendor_spike_multiplier": 3.0,
            "vision_escalation_confidence": 0.85,
        },
    }
