"""Approval endpoints: list requests with authority metadata and record signed decisions."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.approval import ROLE_RANK, match_rule
from app.agents.validation import _vendor_history
from app.auth.deps import authority_for, require_level
from app.database import get_db, utcnow
from app.models import (
    ApprovalRequest,
    ApprovalStatus,
    AuditLog,
    Invoice,
    InvoiceStatus,
    User,
)
from app.schemas import (
    ApprovalActorOut,
    ApprovalDecisionIn,
    ApprovalDecisionOut,
    ApprovalInvoiceOut,
    ApprovalRequestOut,
    ApprovalSignatureOut,
    ExceptionItemOut,
    ExceptionResolveIn,
    ExceptionResolveOut,
)
from app.services.audit import record_audit
from app.services.payment import schedule_mock_payment

router = APIRouter()

_ROLE_LEVEL: dict[str, int] = {
    "auto": 1,
    "manager": 1,
    "admin": 2,
    "dual": 2,
}

def _insufficient_authority_detail(actor_role: str, required_role: str) -> str:
    requirement = "dual admin" if required_role == "dual" else required_role
    return f"A {actor_role} cannot settle a decision that requires {requirement} approval"


def _has_new_vendor_rule(db: Session, invoice_id: str) -> bool:
    return (
        db.execute(
            select(AuditLog.id)
            .where(
                AuditLog.invoice_id == invoice_id,
                AuditLog.rule_fired == "new_vendor_verification",
            )
            .limit(1)
        ).first()
        is not None
    )


def _required_role_for(
    db: Session,
    req: ApprovalRequest,
    invoice: Invoice | None,
    *,
    is_new_vendor: bool,
) -> str:
    """Recompute the required role using the approval agent's rules, never `req.reason`."""
    amount = (
        Decimal(str(invoice.amount))
        if invoice is not None and invoice.amount is not None
        else Decimal(str(req.amount_threshold or 0))
    )
    base_role = match_rule(db, amount).approver_role
    if is_new_vendor and ROLE_RANK.get(base_role, 0) < ROLE_RANK["manager"]:
        return "manager"
    return base_role


def _reconstruct_signatures(
    entries: list[AuditLog], request_id: str
) -> list[ApprovalSignatureOut]:
    """Rebuild ordered signature records for `request_id` from `AuditLog` rows."""
    matched: list[AuditLog] = []
    for entry in entries:
        out_data = entry.output_data or {}
        in_data = entry.input_data or {}
        entry_req_id = out_data.get("request_id") or in_data.get("request_id")
        if entry_req_id == request_id:
            matched.append(entry)

    matched.sort(
        key=lambda e: (
            e.created_at,
            int((e.output_data or {}).get("signature_index") or 0),
        )
    )

    signatures: list[ApprovalSignatureOut] = []
    for entry in matched:
        out_data = entry.output_data or {}
        in_data = entry.input_data or {}
        signatures.append(
            ApprovalSignatureOut(
                user_id=str(out_data.get("actor_id") or ""),
                name=str(out_data.get("actor_name") or ""),
                role=str(out_data.get("actor_role") or ""),
                decision=str(out_data.get("decision") or in_data.get("decision") or ""),
                comment=in_data.get("comment"),
                at=entry.created_at,
            )
        )
    return signatures


def _decision_eligibility(
    req: ApprovalRequest,
    invoice: Invoice | None,
    user: User,
    required_role: str,
    signatures: list[ApprovalSignatureOut],
) -> tuple[bool, str | None]:
    if (
        req.status != ApprovalStatus.PENDING.value
        or invoice is None
        or invoice.status != InvoiceStatus.AWAITING_APPROVAL.value
    ):
        return False, "This request was already resolved"

    user_level = authority_for(user)["level"]
    if user_level == 0:
        return False, "This action requires manager authority or higher"

    needed_level = _ROLE_LEVEL.get(required_role, 1)
    if user_level < needed_level:
        return False, _insufficient_authority_detail(user.role, required_role)

    if any(sig.user_id == user.id for sig in signatures):
        return False, "You already signed this decision"

    return True, None


# Alias without the trailing slash: dev reverse proxies normalise it away.
@router.get("", response_model=list[ApprovalRequestOut])
@router.get("/", response_model=list[ApprovalRequestOut])
def list_approvals(
    user: User = Depends(require_level(0)),
    db: Session = Depends(get_db),
) -> list[ApprovalRequestOut]:
    requests = list(
        db.execute(
            select(ApprovalRequest).order_by(ApprovalRequest.created_at.desc())
        ).scalars()
    )
    if not requests:
        return []

    invoice_ids = list({req.invoice_id for req in requests})
    approver_ids = list({req.approver_id for req in requests if req.approver_id})

    invoices_by_id = {
        inv.id: inv
        for inv in db.execute(select(Invoice).where(Invoice.id.in_(invoice_ids))).scalars()
    }
    approvers_by_id = (
        {
            u.id: u
            for u in db.execute(select(User).where(User.id.in_(approver_ids))).scalars()
        }
        if approver_ids
        else {}
    )
    new_vendor_invoices = set(
        db.execute(
            select(AuditLog.invoice_id)
            .where(
                AuditLog.invoice_id.in_(invoice_ids),
                AuditLog.rule_fired == "new_vendor_verification",
            )
            .distinct()
        ).scalars()
    )

    sig_logs_by_invoice: dict[str, list[AuditLog]] = {}
    for entry in db.execute(
        select(AuditLog)
        .where(
            AuditLog.invoice_id.in_(invoice_ids),
            AuditLog.agent_name == "human",
            AuditLog.action == "approval_signature",
        )
        .order_by(AuditLog.created_at.asc())
    ).scalars():
        sig_logs_by_invoice.setdefault(entry.invoice_id, []).append(entry)

    out: list[ApprovalRequestOut] = []
    for req in requests:
        invoice = invoices_by_id.get(req.invoice_id)
        required_role = _required_role_for(
            db,
            req,
            invoice,
            is_new_vendor=(req.invoice_id in new_vendor_invoices),
        )
        required_signatures = 2 if required_role == "dual" else 1
        signatures = _reconstruct_signatures(
            sig_logs_by_invoice.get(req.invoice_id, []), req.id
        )
        approver_user = (
            approvers_by_id.get(req.approver_id) if req.approver_id else None
        )
        can_decide, blocked_reason = _decision_eligibility(
            req, invoice, user, required_role, signatures
        )

        out.append(
            ApprovalRequestOut(
                id=req.id,
                invoice_id=req.invoice_id,
                approver_id=req.approver_id,
                status=req.status,
                amount_threshold=(
                    float(req.amount_threshold)
                    if req.amount_threshold is not None
                    else None
                ),
                reason=req.reason,
                created_at=req.created_at,
                resolved_at=req.resolved_at,
                required_role=required_role,
                required_signatures=required_signatures,
                signed_count=len(signatures),
                approver=(
                    ApprovalActorOut.model_validate(approver_user)
                    if approver_user is not None
                    else None
                ),
                signatures=signatures,
                can_current_user_decide=can_decide,
                blocked_reason=blocked_reason,
                invoice=(
                    ApprovalInvoiceOut(
                        invoice_number=invoice.invoice_number,
                        vendor_name=invoice.vendor_name,
                        amount=float(invoice.amount),
                        status=invoice.status,
                    )
                    if invoice is not None
                    else None
                ),
            )
        )
    return out


@router.post("/{request_id}/decide", response_model=ApprovalDecisionOut)
def decide_approval(
    request_id: str,
    body: ApprovalDecisionIn,
    user: User = Depends(require_level(1)),
    db: Session = Depends(get_db),
) -> ApprovalDecisionOut:
    req = db.get(ApprovalRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    invoice = db.get(Invoice, req.invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")

    required_role = _required_role_for(
        db,
        req,
        invoice,
        is_new_vendor=_has_new_vendor_rule(db, req.invoice_id),
    )
    required_signatures = 2 if required_role == "dual" else 1
    needed_level = _ROLE_LEVEL.get(required_role, 1)
    if authority_for(user)["level"] < needed_level:
        raise HTTPException(
            status_code=403,
            detail=_insufficient_authority_detail(user.role, required_role),
        )

    if (
        req.status != ApprovalStatus.PENDING.value
        or invoice.status != InvoiceStatus.AWAITING_APPROVAL.value
    ):
        raise HTTPException(
            status_code=409, detail="This request was already resolved"
        )

    sig_entries = list(
        db.execute(
            select(AuditLog)
            .where(
                AuditLog.invoice_id == invoice.id,
                AuditLog.agent_name == "human",
                AuditLog.action == "approval_signature",
            )
            .order_by(AuditLog.created_at.asc())
        ).scalars()
    )
    existing_sigs = _reconstruct_signatures(sig_entries, req.id)
    if any(sig.user_id == user.id for sig in existing_sigs):
        raise HTTPException(
            status_code=409, detail="You already signed this decision"
        )

    sig_index = len(existing_sigs) + 1
    if req.approver_id is None:
        req.approver_id = user.id

    comment_suffix = f": {body.comment}" if body.comment else ""
    input_data = {
        "request_id": req.id,
        "decision": body.decision,
        "comment": body.comment,
    }
    output_data = {
        "actor_id": user.id,
        "actor_name": user.name,
        "actor_role": user.role,
        "decision": body.decision,
        "signature_index": sig_index,
        "request_id": req.id,
    }

    if body.decision == "reject":
        req.status = ApprovalStatus.REJECTED.value
        req.resolved_at = utcnow()
        invoice.status = InvoiceStatus.REJECTED.value
        record_audit(
            db,
            invoice_id=invoice.id,
            agent_name="human",
            action="approval_signature",
            reasoning=(
                f"{user.name} ({user.role}) rejected approval request {req.id} "
                f"for invoice {invoice.invoice_number}{comment_suffix}"
            ),
            rule_fired="human_rejection",
            confidence=1.0,
            input_data=input_data,
            output_data=output_data,
        )
        message = f"Rejected by {user.name} ({user.role})."
    elif required_signatures == 1:
        req.status = ApprovalStatus.APPROVED.value
        req.resolved_at = utcnow()
        invoice.status = InvoiceStatus.APPROVED.value
        schedule_mock_payment(db, invoice)
        record_audit(
            db,
            invoice_id=invoice.id,
            agent_name="human",
            action="approval_signature",
            reasoning=(
                f"{user.name} ({user.role}) approved approval request {req.id} "
                f"for invoice {invoice.invoice_number}{comment_suffix}"
            ),
            rule_fired="human_approval",
            confidence=1.0,
            input_data=input_data,
            output_data=output_data,
        )
        message = f"Approved by {user.name} ({user.role}); payment scheduled."
    else:
        record_audit(
            db,
            invoice_id=invoice.id,
            agent_name="human",
            action="approval_signature",
            reasoning=(
                f"{user.name} ({user.role}) signed ({sig_index}/{required_signatures}) "
                f"approval request {req.id} for invoice {invoice.invoice_number}{comment_suffix}"
            ),
            rule_fired="dual_signature_partial",
            confidence=1.0,
            input_data=input_data,
            output_data=output_data,
        )
        if sig_index < required_signatures:
            message = (
                f"First dual-approval signature recorded by {user.name}; "
                f"awaiting a second admin signature ({sig_index}/{required_signatures})."
            )
        else:
            req.status = ApprovalStatus.APPROVED.value
            req.resolved_at = utcnow()
            invoice.status = InvoiceStatus.APPROVED.value
            schedule_mock_payment(db, invoice)
            first_signer = existing_sigs[0]
            record_audit(
                db,
                invoice_id=invoice.id,
                agent_name="human",
                action="approve",
                reasoning=(
                    f"Dual approval completed for request {req.id} on invoice "
                    f"{invoice.invoice_number} by {first_signer.name} ({first_signer.role}) "
                    f"and {user.name} ({user.role}){comment_suffix}"
                ),
                rule_fired="dual_approval",
                confidence=1.0,
                input_data=input_data,
                output_data={
                    "request_id": req.id,
                    "decision": "approve",
                    "actor_id": user.id,
                    "actor_name": user.name,
                    "actor_role": user.role,
                    "signature_index": sig_index,
                    "signers": [
                        {"user_id": s.user_id, "name": s.name, "role": s.role}
                        for s in existing_sigs
                    ]
                    + [{"user_id": user.id, "name": user.name, "role": user.role}],
                },
            )
            message = (
                f"Dual approval completed by {first_signer.name} and {user.name}; "
                "payment scheduled."
            )

    db.commit()
    return ApprovalDecisionOut(
        approval_status=req.status,
        invoice_status=invoice.status,
        signed=sig_index,
        required=required_signatures,
        message=message,
    )


_BLOCK_CONTROL_RULES = frozenset({"duplicate_detected", "invoice_identity_missing"})
_PASS_VALIDATION_RULES = frozenset({"po_match", "line_items_match", "new_vendor"})


def _exception_context(
    db: Session, invoice: Invoice, user: User
) -> dict:
    """Compute failed rules, triage brief, required waiver authority, and post-waive spend role."""
    entries = list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.invoice_id == invoice.id)
            .order_by(AuditLog.created_at.asc())
        ).scalars()
    )
    failed_rules: list[str] = []
    seen_rules: set[str] = set()
    triage_summary: str | None = None
    triage_action: str | None = None
    for entry in entries:
        if entry.agent_name == "validation" and entry.rule_fired:
            if entry.rule_fired not in _PASS_VALIDATION_RULES and entry.rule_fired not in seen_rules:
                seen_rules.add(entry.rule_fired)
                failed_rules.append(entry.rule_fired)
        if entry.agent_name == "triage" and entry.action == "exception_triage":
            triage_summary = entry.reasoning
            out_data = entry.output_data or {}
            if isinstance(out_data.get("recommended_action"), str):
                triage_action = out_data["recommended_action"]

    requires_admin = bool(_BLOCK_CONTROL_RULES & set(failed_rules))
    is_new_vendor, _ = _vendor_history(db, invoice.vendor_name or "", invoice.id)
    amount = Decimal(str(invoice.amount or 0))
    matched = match_rule(db, amount)
    spend_role = (
        "manager"
        if is_new_vendor and ROLE_RANK.get(matched.approver_role, 0) < ROLE_RANK["manager"]
        else matched.approver_role
    )

    user_level = authority_for(user)["level"]
    can_reject = user_level >= 1
    if user_level == 0:
        can_waive = False
        blocked_reason = "This action requires manager authority or higher"
    elif requires_admin and user_level < 2:
        can_waive = False
        blocked_reason = "Waiving a duplicate or missing-identity control requires admin authority"
    else:
        can_waive = True
        blocked_reason = None

    return {
        "failed_rules": failed_rules,
        "requires_admin": requires_admin,
        "spend_role": spend_role,
        "matched_rule": matched,
        "triage_summary": triage_summary,
        "triage_action": triage_action,
        "can_waive": can_waive,
        "can_reject": can_reject,
        "blocked_reason": blocked_reason,
    }


@router.get("/exceptions", response_model=list[ExceptionItemOut])
@router.get("/exceptions/", response_model=list[ExceptionItemOut])
def list_exceptions(
    user: User = Depends(require_level(0)),
    db: Session = Depends(get_db),
) -> list[ExceptionItemOut]:
    invoices = list(
        db.execute(
            select(Invoice)
            .where(Invoice.status == InvoiceStatus.NEEDS_REVIEW.value)
            .order_by(Invoice.created_at.desc())
        ).scalars()
    )
    out: list[ExceptionItemOut] = []
    for inv in invoices:
        ctx = _exception_context(db, inv, user)
        out.append(
            ExceptionItemOut(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                vendor_name=inv.vendor_name,
                amount=float(inv.amount or 0),
                currency=inv.currency or "USD",
                po_number=inv.po_number,
                created_at=inv.created_at,
                failed_rules=ctx["failed_rules"],
                requires_admin_to_waive=ctx["requires_admin"],
                spend_role_after_waive=ctx["spend_role"],
                triage_summary=ctx["triage_summary"],
                triage_recommended_action=ctx["triage_action"],
                can_current_user_waive=ctx["can_waive"],
                can_current_user_reject=ctx["can_reject"],
                blocked_reason=ctx["blocked_reason"],
            )
        )
    return out


def resolve_invoice_exception(
    invoice_id: str,
    body: ExceptionResolveIn,
    user: User,
    db: Session,
) -> ExceptionResolveOut:
    """Resolve a `needs_review` invoice via reject/void or mandatory-reason waiver."""
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.status != InvoiceStatus.NEEDS_REVIEW.value:
        raise HTTPException(
            status_code=409, detail="This invoice is not awaiting exception review"
        )

    ctx = _exception_context(db, invoice, user)
    reason_text = (body.reason or "").strip()

    if body.decision == "reject":
        final_reason = reason_text or "Rejected and voided during exception review"
        invoice.status = InvoiceStatus.REJECTED.value
        record_audit(
            db,
            invoice_id=invoice.id,
            agent_name="human",
            action="exception_rejection",
            reasoning=f"Rejected by {user.name} ({user.role}): {final_reason}",
            rule_fired="human_rejection",
            confidence=1.0,
            input_data={"decision": "reject", "reason": final_reason},
            output_data={
                "actor_id": user.id,
                "actor_name": user.name,
                "actor_role": user.role,
                "decision": "reject",
            },
        )
        db.commit()
        return ExceptionResolveOut(
            invoice_id=invoice.id,
            decision="reject",
            invoice_status=invoice.status,
            message=f"Rejected by {user.name}.",
        )

    # Waive branch: mandatory >= 10 char justification + authority check + spend ladder.
    if len(reason_text) < 10:
        raise HTTPException(
            status_code=422,
            detail="Exception waiver requires a written justification of at least 10 characters",
        )
    if ctx["requires_admin"] and authority_for(user)["level"] < 2:
        raise HTTPException(
            status_code=403,
            detail="Waiving a duplicate or missing-identity control requires admin authority",
        )

    record_audit(
        db,
        invoice_id=invoice.id,
        agent_name="human",
        action="exception_override",
        reasoning=f"Exception waived by {user.name} ({user.role}): {reason_text}",
        rule_fired="human_override",
        confidence=1.0,
        input_data={"decision": "waive", "reason": reason_text},
        output_data={
            "actor_id": user.id,
            "actor_name": user.name,
            "actor_role": user.role,
            "decision": "waive",
            "waived_rules": ctx["failed_rules"],
        },
    )

    spend_role = ctx["spend_role"]
    matched = ctx["matched_rule"]
    user_level = authority_for(user)["level"]

    if spend_role in ("auto", "manager") or (spend_role == "admin" and user_level >= 2):
        invoice.status = InvoiceStatus.APPROVED.value
        schedule_mock_payment(db, invoice)
        db.commit()
        return ExceptionResolveOut(
            invoice_id=invoice.id,
            decision="waive",
            invoice_status=invoice.status,
            required_role=spend_role,
            signed_count=1,
            required_signatures=1,
            message=f"Exception waived by {user.name}; payment scheduled.",
        )

    if spend_role == "admin":
        req = ApprovalRequest(
            invoice_id=invoice.id,
            status=ApprovalStatus.PENDING.value,
            amount_threshold=matched.min_amount,
            reason=f"Exception waived by {user.name}; awaiting admin spend approval",
        )
        db.add(req)
        db.flush()
        invoice.status = InvoiceStatus.AWAITING_APPROVAL.value
        db.commit()
        return ExceptionResolveOut(
            invoice_id=invoice.id,
            decision="waive",
            invoice_status=invoice.status,
            approval_request_id=req.id,
            required_role="admin",
            signed_count=0,
            required_signatures=1,
            message=f"Exception waived by {user.name}; routed to admin for spend approval.",
        )

    # Dual control (>= $10,000): never bypasses two-distinct-admin approval.
    req = ApprovalRequest(
        invoice_id=invoice.id,
        approver_id=(user.id if user_level >= 2 else None),
        status=ApprovalStatus.PENDING.value,
        amount_threshold=matched.min_amount,
        reason=f"Exception waived by {user.name}; routed for dual-admin approval",
    )
    db.add(req)
    db.flush()
    signed_count = 0
    if user_level >= 2:
        signed_count = 1
        record_audit(
            db,
            invoice_id=invoice.id,
            agent_name="human",
            action="approval_signature",
            reasoning=f"Dual-control signature 1 of 2 recorded by {user.name}: {reason_text}",
            rule_fired="dual_signature_partial",
            confidence=1.0,
            input_data={
                "request_id": req.id,
                "decision": "approve",
                "comment": reason_text,
            },
            output_data={
                "request_id": req.id,
                "actor_id": user.id,
                "actor_name": user.name,
                "actor_role": user.role,
                "decision": "approve",
                "signature_index": 1,
                "required_signatures": 2,
            },
        )
    invoice.status = InvoiceStatus.AWAITING_APPROVAL.value
    db.commit()
    return ExceptionResolveOut(
        invoice_id=invoice.id,
        decision="waive",
        invoice_status=invoice.status,
        approval_request_id=req.id,
        required_role="dual",
        signed_count=signed_count,
        required_signatures=2,
        message=(
            f"Exception waived and signature 1/2 recorded by {user.name}; awaiting second admin."
            if signed_count == 1
            else f"Exception waived by {user.name}; routed for two-admin dual approval."
        ),
    )
