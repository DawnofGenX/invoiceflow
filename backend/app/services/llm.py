"""LLM client for the opencode-go collection (OpenAI-compatible chat dialect).

CRITICAL: opencode-go requires an `x-opencode-session` header (any non-empty
string). Without it every request returns HTTP 400 "MissingSessionID".
"""
import base64
import json
import random
import re
import time
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.config import settings

_CHAT_ENDPOINT = "/chat/completions"
_BACKOFF_CAP_SECONDS = 30.0


class LLMError(Exception):
    """Raised when the LLM call fails or returns an unusable payload."""


class LLMUnavailableError(LLMError):
    """Upstream stayed down past the bounded retry budget.

    Subclass of LLMError so existing `except llm.LLMError` call sites keep
    working; callers that want to degrade gracefully catch this to produce a
    deterministic low-confidence fallback instead of failing the request.
    """


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.opencode_api_key}",
        "x-opencode-session": settings.opencode_session,
        "Content-Type": "application/json",
    }


def _transient(status_code: int) -> bool:
    """429 and 5xx are retryable; every other status is permanent."""
    return status_code == 429 or status_code >= 500


def fallback_classify(text: str) -> dict[str, Any]:
    """Deterministic classification used when the upstream LLM is unavailable.

    Mirrors the stub's structural heuristics but flags itself as degraded
    (rule_fired marker + low confidence) so the audit trail never hides it.
    """
    result = _stub_classify(text)
    return {**result, "confidence": 0.2, "rule_fired": "llm_unavailable"}


def fallback_triage(issues: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic exception triage brief used when the LLM is unavailable."""
    base = _stub_triage(issues)
    return {
        **base,
        "confidence": 0.35,
        "rule_fired": "llm_unavailable",
        "summary": (
            f"{base['summary']} (LLM upstream unavailable; deterministic triage applied.)"
        ),
    }


def fallback_extract(text: str) -> dict[str, Any]:
    """Deterministic extraction used when the upstream LLM is unavailable.

    Reuses the stub's labelled-field regex parsing (same semantics, so a
    genuine duplicate still validates identically) with an explicit
    llm_unavailable marker and low confidence.
    """
    result = _stub_extract(text)
    return {
        **result,
        "confidence": 0.2,
        "rule_fired": "llm_unavailable",
        "reasoning": (
            "LLM upstream unavailable after bounded retries; fields recovered "
            "deterministically from labelled text — verify before payment. "
            + result["reasoning"]
        ),
    }


def _http_post(payload: dict[str, Any], timeout: float) -> tuple[dict, int]:
    """Single raw attempt against the gateway. No retry logic lives here.

    Raises httpx.HTTPStatusError / httpx.HTTPError on transport or HTTP
    failure; `_post` classifies retryability. Response bodies are truncated
    and request headers (API keys) are never included in any error text.
    """
    url = settings.opencode_base_url.rstrip("/") + _CHAT_ENDPOINT
    t0 = time.time()
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, headers=_headers(), json=payload)
        resp.raise_for_status()
        data = resp.json()
    elapsed_ms = int((time.time() - t0) * 1000)
    return data, elapsed_ms


def _retry_delay(exc: httpx.HTTPError | None, attempt: int) -> float:
    """Retry-After wins (exact); otherwise exponential backoff + jitter, capped."""
    if isinstance(exc, httpx.HTTPStatusError):
        raw = exc.response.headers.get("Retry-After")
        if raw:
            try:
                return min(float(raw), _BACKOFF_CAP_SECONDS)
            except ValueError:
                pass
    base = settings.llm_backoff_base_seconds * (2 ** (attempt - 1))
    return min(base + random.uniform(0.0, base * 0.25), _BACKOFF_CAP_SECONDS)


def _post(payload: dict[str, Any], timeout: float) -> tuple[dict, int]:
    """Bounded retry wrapper around `_http_post`.

    Retries transient upstream failures only (429, 5xx, timeouts, connection
    errors) with exponential backoff + jitter, honoring Retry-After. Permanent
    4xx responses (400/401/403/...) fail fast as LLMError. When the bounded
    budget is exhausted the call raises LLMUnavailableError so callers can
    degrade to a deterministic fallback instead of failing the request.
    """
    attempts = max(1, settings.llm_max_attempts)
    last_exc: httpx.HTTPError | None = None
    for attempt in range(1, attempts + 1):
        try:
            return _http_post(payload, timeout)
        except httpx.HTTPError as e:
            last_exc = e
            if isinstance(e, httpx.HTTPStatusError) and not _transient(
                e.response.status_code
            ):
                # Permanent verdict from the gateway: fail fast, never retry.
                raise LLMError(
                    f"LLM HTTP {e.response.status_code}: {e.response.text[:500]}"
                ) from e
            if attempt >= attempts:
                break
            time.sleep(_retry_delay(e, attempt))
    detail = (
        f"LLM HTTP {last_exc.response.status_code}: {last_exc.response.text[:200]}"
        if isinstance(last_exc, httpx.HTTPStatusError)
        else f"LLM request failed: {last_exc}"
    )
    raise LLMUnavailableError(
        f"LLM upstream unavailable after {attempts} attempt(s): {detail}"
    ) from last_exc


def _extract_content(data: dict) -> str:
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError(f"Unexpected LLM response shape: {str(data)[:500]}") from e


# ---------------------------------------------------------------------------
# Offline deterministic stub (LLM_STUB=1)
#
# Used by the test suite and CI so the whole pipeline can be exercised with no
# network and no API key. It is NOT a language model: it parses the
# well-formed sample documents with regexes. Anything outside tests should run
# against the real gateway.
# ---------------------------------------------------------------------------

_CONTRACT_MARKERS = ("AGREEMENT", "CONTRACT", "TERMS AND CONDITIONS", "STATEMENT OF WORK")


def _first_match(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return m.group(1).strip() if m else None


def _money(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(Decimal(value.replace(",", "").replace("$", "").strip()))
    except (InvalidOperation, ValueError):
        return None


def _stub_classify(text: str) -> dict[str, Any]:
    upper = text.upper()
    has_total = "TOTAL:" in upper
    if "INVOICE" in upper and has_total:
        return {
            "document_type": "invoice",
            "confidence": 0.97,
            "reasoning": "The document is titled INVOICE and carries a line-item table with a "
            "grand Total, which is the structural signature of a bill.",
        }
    if any(marker in upper for marker in _CONTRACT_MARKERS):
        return {
            "document_type": "contract",
            "confidence": 0.93,
            "reasoning": "The document contains agreement/contract language and no billed totals, "
            "so it is a legal document rather than an invoice.",
        }
    if has_total:
        return {
            "document_type": "receipt",
            "confidence": 0.72,
            "reasoning": "A total is present but the document is not titled INVOICE; the closest "
            "classification is a receipt.",
        }
    return {
        "document_type": "other",
        "confidence": 0.6,
        "reasoning": "No invoice title, billed total or contract language was found.",
    }


def _stub_extract(text: str) -> dict[str, Any]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    vendor = None
    for index, line in enumerate(lines):
        if line.upper().startswith("INVOICE") and index + 1 < len(lines):
            vendor = lines[index + 1]
            break

    items: list[dict[str, Any]] = []
    for line in lines:
        m = re.match(
            r"^(?P<desc>.+?)\s{2,}(?P<qty>\d+(?:\.\d+)?)\s+(?P<unit>\d+(?:\.\d+)?)\s+"
            r"(?P<total>\d+(?:\.\d+)?)$",
            line,
        )
        if m and "unit price" not in line.lower():
            items.append(
                {
                    "description": m.group("desc").strip(),
                    "quantity": float(m.group("qty")),
                    "unit_price": float(m.group("unit")),
                    "total": float(m.group("total")),
                }
            )

    return {
        "vendor_name": vendor,
        "vendor_email": _first_match(r"([\w.+-]+@[\w-]+\.[\w.-]+)", text),
        "invoice_number": _first_match(r"Invoice Number:\s*(\S+)", text),
        "amount": _money(_first_match(r"Total:\s*\$?([\d,]+(?:\.\d{2})?)", text)),
        "currency": "USD",
        "tax_amount": None,
        "invoice_date": _first_match(r"Invoice Date:\s*(\d{4}-\d{2}-\d{2})", text),
        "due_date": _first_match(r"Due Date:\s*(\d{4}-\d{2}-\d{2})", text),
        "po_number": _first_match(r"PO Number:\s*(\S+)", text),
        "line_items": items,
        "confidence": 0.94 if items else 0.78,
        "reasoning": (
            f"Read the vendor name, invoice number, dates and {len(items)} line item(s) directly "
            "from the labelled fields; the amount is the stated grand total."
        ),
    }


def _stub_triage(issues: list[dict[str, Any]]) -> dict[str, Any]:
    checks = {str(i.get("check", "")).lower() for i in issues}
    reasons = "; ".join(str(i.get("reason", "")).strip() for i in issues if i.get("reason"))
    if "duplicate" in checks:
        return {
            "recommended_action": "reject",
            "summary": (
                f"Duplicate control fired ({reasons or 'matching invoice signature'}). "
                "Reject as duplicate unless the prior invoice was voided; admin waiver is required to override."
            ),
            "confidence": 0.94,
        }
    if "invoice_identity" in checks:
        return {
            "recommended_action": "request_revised_invoice",
            "summary": (
                "Document lacks an invoice number or positive payable total. "
                "Request a complete invoice from the supplier or reject; admin authority is required to waive."
            ),
            "confidence": 0.92,
        }
    if "po_match" in checks or "line_item_compare" in checks:
        return {
            "recommended_action": "verify_po",
            "summary": (
                f"PO or line-item discrepancy detected ({reasons or 'variance against PO'}). "
                "Confirm the variance against the purchase order or waive with a written manager justification."
            ),
            "confidence": 0.91,
        }
    return {
        "recommended_action": "waive_with_justification",
        "summary": (
            f"Validation flagged {len(issues) or 1} issue(s): {reasons or 'review required'}. "
            "Review supporting document and either reject or waive with a written audit reason."
        ),
        "confidence": 0.89,
    }


def _stub_json(messages: list[dict[str, Any]]) -> dict[str, Any]:
    blob = "\n".join(str(m.get("content", "")) for m in messages)
    if '"recommended_action"' in blob:
        # Extract any JSON issues list if embedded, else synthesize generic triage.
        m = re.search(r"ISSUES_JSON:\s*(\[.*?\])\s*$", blob, re.S)
        issues: list[dict[str, Any]] = []
        if m:
            try:
                issues = json.loads(m.group(1))
            except json.JSONDecodeError:
                issues = []
        return _stub_triage(issues)
    if '"document_type"' in blob:
        return _stub_classify(blob)
    return _stub_extract(blob)


def complete(
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.0,
    max_tokens: int = 2048,
    timeout: float | None = None,
) -> tuple[str, int]:
    """Single-turn chat completion. Returns (text, duration_ms)."""
    if settings.llm_stub:
        return json.dumps(_stub_json(messages)), 3
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    data, elapsed_ms = _post(payload, settings.llm_timeout_seconds if timeout is None else timeout)
    return _extract_content(data), elapsed_ms


def complete_json(
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.0,
    max_tokens: int = 4096,
    timeout: float | None = None,
) -> tuple[dict, int]:
    """Chat completion constrained to JSON. Returns (parsed_dict, duration_ms)."""
    if settings.llm_stub:
        return _stub_json(messages), 3
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    data, elapsed_ms = _post(payload, settings.llm_timeout_seconds if timeout is None else timeout)
    text = _extract_content(data)

    try:
        return json.loads(text), elapsed_ms
    except json.JSONDecodeError:
        # Fallback: pull the first {...} block out of a chatty response.
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1]), elapsed_ms
            except json.JSONDecodeError as e:
                raise LLMError(f"LLM returned invalid JSON: {text[:500]}") from e
        raise LLMError(f"LLM returned no JSON object: {text[:500]}")


def complete_vision_json(
    model: str,
    system: str,
    user_prompt: str,
    image_png: bytes,
    *,
    temperature: float = 0.0,
    max_tokens: int = 2048,
    timeout: float | None = None,
) -> tuple[dict, int]:
    """Multimodal JSON completion over a PNG page image. Returns (parsed_dict, duration_ms)."""
    if settings.llm_stub:
        return (
            {
                "vendor_name": None,
                "invoice_number": None,
                "amount": None,
                "invoice_date": None,
                "due_date": None,
                "po_number": None,
                "tax_amount": None,
                "confidence": 0.91,
                "reasoning": "Offline stub: visual layout verified against OCR extraction.",
            },
            3,
        )

    b64 = base64.b64encode(image_png).decode("ascii")
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ],
            },
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    data, elapsed_ms = _post(payload, settings.llm_timeout_seconds if timeout is None else timeout)
    text = _extract_content(data)

    try:
        return json.loads(text), elapsed_ms
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1]), elapsed_ms
            except json.JSONDecodeError as e:
                raise LLMError(f"Vision LLM returned invalid JSON: {text[:500]}") from e
        raise LLMError(f"Vision LLM returned no JSON object: {text[:500]}")
