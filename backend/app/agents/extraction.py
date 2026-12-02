"""Extraction agent — pulls structured invoice fields out of the raw text and
persists them to the Invoice row so validation/approval read consistent state.
"""
import re
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Invoice, LineItem
from app.services import llm
from app.services.audit import record_audit
from app.services.events import bus

_SYSTEM = (
    "You are the Extraction Agent of an accounts-payable system. "
    "Extract structured invoice data from the document text. "
    "Return JSON only. Use null for any field not present."
)

_SCHEMA_HINT = """Return a JSON object with exactly these keys:
{
  "vendor_name": string,
  "vendor_email": string or null,
  "invoice_number": string,
  "amount": number,
  "currency": string (default "USD"),
  "tax_amount": number or null,
  "invoice_date": "YYYY-MM-DD" or null,
  "due_date": "YYYY-MM-DD" or null,
  "po_number": string or null,
  "line_items": [{"description": string, "quantity": number, "unit_price": number, "total": number}],
  "confidence": 0.0-1.0,
  "reasoning": string
}"""


def _dec(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("$", "").strip())
    except Exception:
        return None


def _date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception:
        return None


# --- Due-date recovery -------------------------------------------------------
# The model reads an explicit "Due:" line reliably but returns null when the due
# date is absent from the prompt's expected slot. These helpers only ever derive
# a date the document itself supports: an explicit due line, or payment terms
# ("Net 30") applied to the invoice date. A document that states neither yields
# null — the system does not invent a payment date.

_DUE_LABEL = r"(?:due(?:\s*date)?|payment\s+due|pay\s+by)"
_ISO = r"(\d{4}-\d{2}-\d{2})"
_DMY = r"(\d{1,2})/(\d{1,2})/(\d{4})"
_WORD_DATE = r"(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(\d{4})"

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _slash_date(a: int, b: int, y: int) -> date | None:
    """Resolve d/m/y vs m/d/y only when one reading is impossible.

    "02/06/2026" is genuinely ambiguous, so it resolves to nothing rather than
    guessing a payment date six months out.
    """
    if a > 12 and b <= 12:
        return _safe_date(y, b, a)
    if b > 12 and a <= 12:
        return _safe_date(y, a, b)
    return None


def _explicit_due_date(raw_text: str) -> date | None:
    text = raw_text or ""
    m = re.search(rf"{_DUE_LABEL}\s*[:\-—]?\s*{_ISO}", text, re.I)
    if m:
        return _safe_date(int(m.group(1)[:4]), int(m.group(1)[5:7]), int(m.group(1)[8:10]))
    m = re.search(rf"{_DUE_LABEL}\s*[:\-—]?\s*{_WORD_DATE}", text, re.I)
    if m:
        mon = _MONTHS.get(m.group(2)[:3].lower())
        if mon:
            return _safe_date(int(m.group(3)), mon, int(m.group(1)))
    m = re.search(rf"{_DUE_LABEL}\s*[:\-—]?\s*{_DMY}", text, re.I)
    if m:
        return _slash_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def _explicit_invoice_date(raw_text: str) -> date | None:
    text = raw_text or ""
    label = r"(?:invoice\s*date|dated|date)"
    m = re.search(rf"{label}\s*[:\-—]?\s*{_ISO}", text, re.I)
    if m:
        return _safe_date(int(m.group(1)[:4]), int(m.group(1)[5:7]), int(m.group(1)[8:10]))
    m = re.search(rf"{label}\s*[:\-—]?\s*{_DMY}", text, re.I)
    if m:
        return _slash_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def _payment_term_days(raw_text: str) -> int | None:
    m = re.search(r"\bnet\s*(\d{1,3})\b", raw_text or "", re.I)
    return int(m.group(1)) if m else None


def _resolve_due_date(result: dict, raw_text: str) -> tuple[date | None, str | None]:
    """Return (due_date, source) where source explains a derived date."""
    parsed = _date(result.get("due_date"))
    if parsed:
        return parsed, "document"
    explicit = _explicit_due_date(raw_text)
    if explicit:
        return explicit, "document_text"
    days = _payment_term_days(raw_text)
    if days is not None:
        base = _date(result.get("invoice_date")) or _explicit_invoice_date(raw_text)
        if base:
            return base + timedelta(days=days), f"terms_net_{days}"
    return None, None


def run(state: dict, db: Session) -> dict:
    invoice_id = state["invoice_id"]
    raw_text = state.get("raw_text", "")
    doc_type = state.get("document_type", "invoice")
    invoice = db.get(Invoice, invoice_id)

    bus.publish(
        invoice_id,
        {
            "type": "agent_started",
            "agent": "extraction",
            "action": "extract_fields",
            "status": "running",
            "invoice_status": "extracting",
        },
    )

    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": f"{_SCHEMA_HINT}\n\nDocument text:\n{raw_text[:6000]}"},
    ]

    try:
        result, duration_ms = llm.complete_json(settings.llm_reasoning_model, messages)
    except llm.LLMError as e:
        # Deterministic degradation for ANY upstream failure (retries already
        # exhausted for transient ones): recover labelled fields from the text
        # itself (same parsing semantics as the stub, so duplicate/fraud
        # checks stay consistent), low confidence, llm_unavailable marker.
        # The request still completes — it never 500s on an upstream outage.
        result = llm.fallback_extract(raw_text)
        duration_ms = 0
        result["reasoning"] = f"{result['reasoning']} (upstream: {e})"

    confidence = float(result.get("confidence", 0.0))
    reasoning = str(result.get("reasoning", ""))

    # Persist extracted fields to the Invoice row (validation reads these).
    invoice.vendor_name = str(result.get("vendor_name") or "")[:255]
    invoice.vendor_email = result.get("vendor_email")
    invoice.invoice_number = str(result.get("invoice_number") or "")[:64]
    invoice.amount = _dec(result.get("amount")) or Decimal("0")
    invoice.currency = str(result.get("currency") or "USD")[:8]
    invoice.tax_amount = _dec(result.get("tax_amount"))
    invoice.invoice_date = _date(result.get("invoice_date"))
    invoice.due_date, due_source = _resolve_due_date(result, raw_text)
    if due_source and due_source != "document":
        result["due_date_source"] = due_source
        result["due_date"] = invoice.due_date.isoformat() if invoice.due_date else None
    invoice.po_number = result.get("po_number")
    invoice.extracted_data = result
    invoice.confidence_score = confidence

    # Persist line items (fresh invoice — clear guards against re-run duplicates).
    invoice.line_items.clear()
    for li in result.get("line_items") or []:
        invoice.line_items.append(
            LineItem(
                description=str(li.get("description") or "")[:255],
                quantity=_dec(li.get("quantity")) or Decimal("0"),
                unit_price=_dec(li.get("unit_price")) or Decimal("0"),
                total=_dec(li.get("total")) or Decimal("0"),
            )
        )

    record_audit(
        db,
        invoice_id=invoice_id,
        agent_name="extraction",
        action="extract_fields",
        reasoning=reasoning,
        rule_fired=result.get("rule_fired"),
        confidence=confidence,
        input_data={"document_type": doc_type, "raw_text_preview": raw_text[:500]},
        output_data={
            "vendor_name": result.get("vendor_name"),
            "invoice_number": result.get("invoice_number"),
            "amount": result.get("amount"),
            "po_number": result.get("po_number"),
        },
        duration_ms=duration_ms,
    )

    bus.publish(
        invoice_id,
        {
            "type": "agent_done",
            "agent": "extraction",
            "action": "extract_fields",
            "status": "done",
            "reasoning": reasoning,
            "confidence": confidence,
            "vendor_name": result.get("vendor_name"),
            "amount": result.get("amount"),
        },
    )

    return {
        "extracted_data": result,
        "current_step": "extraction",
        "confidence_scores": {**state.get("confidence_scores", {}), "extraction": confidence},
    }
