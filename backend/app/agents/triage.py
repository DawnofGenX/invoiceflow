"""Exception triage agent — synthesizes an operator remediation brief when validation fails."""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Invoice, PurchaseOrder
from app.services import llm
from app.services.audit import record_audit
from app.services.events import bus

_SYSTEM = (
    "You are the Exception Triage Agent of an accounts-payable control system. "
    "Given a held invoice and its failed deterministic validation controls, write a concise, "
    "actionable remediation brief for a human reviewer. Return JSON only."
)


def run(state: dict, db: Session) -> dict:
    invoice_id = state["invoice_id"]
    invoice = db.get(Invoice, invoice_id)
    validation = state.get("validation_result") or {}
    issues = validation.get("issues") or []

    bus.publish(
        invoice_id,
        {
            "type": "agent_started",
            "agent": "triage",
            "action": "exception_triage",
            "status": "running",
            "invoice_status": "needs_review",
        },
    )

    po_summary = None
    if invoice is not None and invoice.po_number:
        po = db.execute(
            select(PurchaseOrder).where(PurchaseOrder.po_number == invoice.po_number)
        ).scalar_one_or_none()
        if po is not None:
            po_summary = {
                "po_number": po.po_number,
                "vendor_name": po.vendor_name,
                "total_amount": float(po.total_amount),
                "status": po.status,
            }

    issues_json = json.dumps(issues, default=str)
    prompt = (
        'Return a JSON object: {"recommended_action": "reject|verify_po|request_revised_invoice|waive_with_justification", '
        '"summary": "1-2 sentence cited remediation brief", "confidence": 0.0-1.0}.\n'
        f"Invoice: vendor={invoice.vendor_name if invoice else ''}, "
        f"number={invoice.invoice_number if invoice else ''}, "
        f"amount={float(invoice.amount) if invoice and invoice.amount is not None else 0.0}, "
        f"po={invoice.po_number if invoice else None}\n"
        f"Matched PO: {json.dumps(po_summary) if po_summary else 'none'}\n"
        f"ISSUES_JSON: {issues_json}"
    )

    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": prompt},
    ]

    rule_fired = "triage_brief"
    try:
        result, duration_ms = llm.complete_json(settings.llm_reasoning_model, messages)
    except llm.LLMError:
        result = llm.fallback_triage(issues)
        duration_ms = 0
        rule_fired = str(result.get("rule_fired") or "llm_unavailable")

    rec_action = str(result.get("recommended_action") or "waive_with_justification")
    summary = str(result.get("summary") or "").strip() or (
        "Validation failed; review the cited control findings before waiving or rejecting."
    )
    confidence = max(0.0, min(1.0, float(result.get("confidence") or 0.0)))

    record_audit(
        db,
        invoice_id=invoice_id,
        agent_name="triage",
        action="exception_triage",
        reasoning=summary,
        rule_fired=rule_fired,
        confidence=confidence,
        input_data={"issues": issues, "po_summary": po_summary},
        output_data={"recommended_action": rec_action},
        duration_ms=duration_ms,
    )

    bus.publish(
        invoice_id,
        {
            "type": "agent_done",
            "agent": "triage",
            "action": "exception_triage",
            "status": "done",
            "rule_fired": rule_fired,
            "recommended_action": rec_action,
            "reasoning": summary,
            "confidence": confidence,
            "duration_ms": duration_ms,
        },
    )

    return {
        "triage_brief": {
            "recommended_action": rec_action,
            "summary": summary,
            "confidence": confidence,
        },
        "current_step": "triage",
    }
