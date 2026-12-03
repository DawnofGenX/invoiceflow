# Portfolio Export Report (A7)

## Files and line ranges touched

- `backend/app/services/portfolio_export.py` (new, lines 1-382): `collect(db, status=None, vendor=None)`, `to_json(payload)`, and `to_pdf(payload)` (letter portrait, 9pt body/tables, cover block, repeating-header register table, rules fired table, per-invoice decision trail appendix, and valid 1-page PDF on empty registers).
- `backend/app/api/exports.py` (new, lines 1-63): `GET /api/exports/register` and trailing-slash alias `GET /api/exports/register/` gated with `require_level(0)`, validating `format` (`json`|`pdf`) and `status` (`InvoiceStatus`), returning `application/json` or `application/pdf` with `Content-Disposition: attachment; filename="invoiceflow-register-YYYYMMDD.<ext>"`.
- `backend/app/main.py` (lines 7 and 48): imported `exports` and mounted `exports.router` at `/api/exports`.
- `backend/tests/test_portfolio_export.py` (new, lines 1-308): tests covering unauthenticated 401, empty DB JSON/PDF exports, invalid format/status 400 errors, 3-invoice portfolio counts, status & URL-encoded vendor filters, deterministic ordering across calls, `primary_rule` selection (last non-null rule), two-decimal string amounts, and PDF generation with XML-special characters.
- `frontend/lib/api.ts` (lines 307-319): added `exportRegisterUrl(format, { status, vendor })`.
- `frontend/app/audit/page.tsx` (lines 286-331): added the `Register export` block (`Register JSON` and `Register PDF` plain anchor links) below the existing `Print report` / `Export JSON` / `Export PDF` controls using existing security-print tokens.

## Payload contract

```json
{
  "product": "InvoiceFlow",
  "generated_at": "<UTC ISO8601>",
  "filters": {
    "status": null,
    "vendor": null
  },
  "totals": {
    "invoice_count": 0,
    "total_amount": "0.00",
    "by_status": {},
    "by_currency": {}
  },
  "invoices": [
    {
      "id": "<uuid>",
      "invoice_number": "INV-...",
      "vendor_name": "...",
      "amount": "0.00",
      "currency": "USD",
      "status": "paid",
      "confidence": 0.96,
      "created_at": "<ISO8601>",
      "primary_rule": "<last non-null rule_fired or null>",
      "audit_entry_count": 0,
      "audit_actions": ["..."],
      "decision_trail": [
        {
          "at": "<ISO8601>",
          "agent": "...",
          "action": "...",
          "rule_fired": "...",
          "confidence": 0.96,
          "reasoning": "...",
          "duration_ms": 12
        }
      ]
    }
  ],
  "rules_fired": [
    {
      "rule": "...",
      "count": 1
    }
  ],
  "agents": [
    {
      "agent": "...",
      "count": 1
    }
  ]
}
```

- Invoices are ordered deterministically by `(created_at, invoice_number, id)` ascending.
- `decision_trail` and `audit_actions` are ordered by `(created_at, id)` ascending.
- `primary_rule` is the last non-null/non-empty `rule_fired` in `decision_trail` (`null` when none).
- All monetary amounts (`totals.total_amount`, `totals.by_currency[*]`, `invoices[*].amount`) are formatted as two-decimal strings via `Decimal.quantize(Decimal("0.01"))`.

## Live probe (`127.0.0.1:8094`)

Backend launched with:

```bash
env -u http_proxy -u https_proxy LLM_STUB=1 \
  DATABASE_URL="sqlite:////home/hermes/.hermes/cache/scratch/export/run.db" \
  UPLOAD_DIR=/home/hermes/.hermes/cache/scratch/export/uploads \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8094
```

Seeded via `POST /api/seed/` as `daniel.okeefe@invoiceflow.demo` (admin) -> `{"seeded":true,"purchase_orders":3,"prior_invoices":3}`, then uploaded `sample-clean.pdf` (`payment_scheduled`) and `sample-new-vendor.pdf` (`awaiting_approval`) as `maya.raman@invoiceflow.demo` (manager).

### JSON export (`GET /api/exports/register?format=json`)

Headers + first 40 lines:

```http
HTTP/1.1 200 OK
date: Thu, 03 Dec 2026 16:25:52 GMT
server: uvicorn
content-disposition: attachment; filename="invoiceflow-register-20261203.json"
content-length: 9757
content-type: application/json
vary: Origin
```

```json
{
  "product": "InvoiceFlow",
  "generated_at": "2026-12-03T16:25:53.856362+00:00",
  "filters": {
    "status": null,
    "vendor": null
  },
  "totals": {
    "invoice_count": 5,
    "total_amount": "9030.00",
    "by_status": {
      "awaiting_approval": 1,
      "paid": 3,
      "payment_scheduled": 1
    },
    "by_currency": {
      "USD": "9030.00"
    }
  },
  "invoices": [
    {
      "id": "dba380ec-810a-4387-acc6-974f61dbbc98",
      "invoice_number": "INV-2024-900",
      "vendor_name": "Acme Industrial Supply",
      "amount": "400.00",
      "currency": "USD",
      "status": "paid",
      "confidence": null,
      "created_at": "2026-12-03T16:25:53.093756",
      "primary_rule": null,
      "audit_entry_count": 0,
      "audit_actions": [],
      "decision_trail": []
    },
    {
      "id": "5bdddbe2-c365-4c36-ad11-5e986fd20f47",
      "invoice_number": "INV-2024-010",
      "vendor_name": "Baker Manufacturing",
      "amount": "980.00",
      "currency": "USD",
```

### PDF export (`GET /api/exports/register?format=pdf`)

Headers + size/page verification (`pypdf` + `pdftotext`):

```http
HTTP/1.1 200 OK
date: Thu, 03 Dec 2026 16:25:52 GMT
server: uvicorn
content-disposition: attachment; filename="invoiceflow-register-20261203.pdf"
content-length: 7049
content-type: application/pdf
vary: Origin
```

- Byte size: `7049` bytes
- Header: `%PDF-1.4`
- Page count (`pypdf.PdfReader`): `3` pages

## Test & lint output

- Backend pytest (`cd backend && LLM_STUB=1 .venv/bin/python -m pytest -q`):
  - `90 passed` (86 baseline + 4 tests in `backend/tests/test_portfolio_export.py`)
- Frontend typecheck & lint (`cd frontend && npx tsc --noEmit && npm run lint`):
  - Exited `0` with no errors or warnings.

## Browser proof & screenshots

Verified with `/usr/bin/python3` + Playwright Chromium against Next dev server (`http://127.0.0.1:3094` proxying `/api/*` to `http://127.0.0.1:8094`), signed in as `auditor@invoiceflow.demo`:

- `1440x900`: `scrollWidth === clientWidth` (`1440 === 1440`), screenshot saved at `/home/hermes/.hermes/cache/scratch/export/audit_1440.png`
- `390x844`: `scrollWidth === clientWidth` (`390 === 390`), screenshot saved at `/home/hermes/.hermes/cache/scratch/export/audit_390.png`
- Download events triggered from `/audit`:
  - Clicking `Register PDF`: `invoiceflow-register-20261203.pdf` (`7049` bytes, header `b'%PDF-1.4'`)
  - Clicking `Register JSON`: `invoiceflow-register-20261203.json`

## Notes / deliberately left out

- `frontend/app/audit/page.tsx` currently has agent and rule filters for the trail view but no status filter state, so the `Register JSON` and `Register PDF` links export the full unfiltered portfolio (`exportRegisterUrl("json")` / `exportRegisterUrl("pdf")`) rather than adding an unrequested status dropdown on `/audit`.
- Untouched per constraints: `backend/app/api/audit.py`, `scripts/record_demo.py`, `scripts/make_narration.py`, `scripts/build_demo_video.py`, `scripts/e2e_smoke.py`, `backend/demo-data/`, `docs/DIRECTION.md`, design tokens, auth code, approval logic, agents, DB schema/migrations, and git commit/push.
