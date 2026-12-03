# Metrics Consistency Report (A9)

## 1. The Defect

Before this change, InvoiceFlow computed automated settlement counts independently in two endpoints using conflicting status-only heuristics:

1. **Dashboard (`backend/app/api/dashboard.py:46-47` before edit):**
   `auto_approved` summed `payment_scheduled + approved`. This had two bugs:
   - Any invoice signed by a manager or dual admins (`agent_name == "human"`, `action == "approval_signature"`) also lands in `approved` → `payment_scheduled`, so human-approved payments were counted as `auto_approved`.
   - `paid` invoices without a human signature were excluded from `auto_approved`.
2. **Audit summary (`backend/app/api/audit.py:61-67` before edit):**
   `automated_invoices` summed `payment_scheduled + paid`, excluding `approved` and still including human-signed `payment_scheduled`/`paid` invoices, producing a different population and automation rate than `/api/dashboard/`.

## 2. Single Definition Implemented

Created `backend/app/services/metrics.py` with a single SQL-backed helper `automation_counts(db: Session) -> dict`:

- **Settled:** invoice `status` in `("approved", "payment_scheduled", "paid")`.
- **Automated:** settled **AND** no `audit_logs` row for that `invoice_id` has `agent_name == "human"` and `action == "approval_signature"` (checked via SQL `EXISTS` subquery on `audit_logs`).
- **Human-signed:** settled **AND** at least one `audit_logs` row with `agent_name == "human"` and `action == "approval_signature"`.
- **Held:** `status` in `("awaiting_approval", "needs_review")`.
- **Rejected:** `status == "rejected"` (even if a human signed a rejection, it stays in `rejected` rather than `human_signed` or `settled`).
- **Automation rate:** `round(automated / total_invoices, 3)` (`0.0` when `total_invoices == 0`).
- **Definition string:** `"Automated = settled without a human signature."`

## 3. Files and Line Ranges Touched

| File | Lines | Change |
| --- | --- | --- |
| `backend/app/services/metrics.py` | 1–71 | New module defining `AUTOMATION_DEFINITION` and `automation_counts(db)` using SQL `CASE` + `EXISTS` subquery on `audit_logs`. |
| `backend/app/schemas/common.py` | 5–15 | Added `human_signed: int`, `automation_rate: float`, `automation_definition: str` to `DashboardStats`. |
| `backend/app/api/dashboard.py` | 11, 41–52 | Replaced status-only `auto_approved` logic with `automation_counts(db)`; populated `total_invoices`, `auto_approved`, `human_signed`, `automation_rate`, `automation_definition`. |
| `backend/app/api/audit.py` | 8, 17–18, 25, 65–66, 86–89 | Replaced status-only `automated`/`human` counts with `automation_counts(db)`; exposed `automated_invoices`, `human_review_invoices`, `automation_rate`, and `automation_definition`. |
| `frontend/lib/api.ts` | 15–16, 123–125, 154 | Added `AUTOMATION_DEFINITION_FALLBACK` constant and optional `human_signed`, `automation_rate`, `automation_definition` fields on `DashboardStats` and `AuditSummary`. |
| `frontend/app/page.tsx` | 7, 24–46, 516–522 | Extended `LedgerStat` with `caption` and displayed `stats?.automation_definition ?? AUTOMATION_DEFINITION_FALLBACK` under `Auto-approved` in `text-ink-2` mono. |
| `frontend/app/audit/page.tsx` | 7, 40–65, 331–344 | Extended `BillboardCell` with `caption` and displayed `summary?.automation_definition ?? AUTOMATION_DEFINITION_FALLBACK` under `Automation rate` in `text-ink-2` mono. |
| `backend/tests/test_metrics_consistency.py` | 1–257 | Added 4 tests covering empty DB, 5-invoice mixed cohort + `dashboard()`/`audit_summary()` parity, non-disqualifying agent/non-signature logs, and HTTP round-trip after human approval. |

## 4. Numbers Changed vs. Before (Post-Smoke Cohort)

On the fresh port-8097 database after running `scripts/e2e_smoke.py` (10 total invoices: 3 seeded `paid`, 2 `payment_scheduled` — 1 auto-approved and 1 human-signed — 1 `awaiting_approval`, 2 `needs_review`, 2 `rejected`):

| Metric | Before (status-only) | After (`automation_counts`) |
| --- | --- | --- |
| `/api/dashboard/` `auto_approved` | `2` (`payment_scheduled + approved`; missed 3 `paid`, included 1 human-signed) | `4` (3 `paid` + 1 auto `payment_scheduled`) |
| `/api/dashboard/` `human_signed` | N/A | `1` |
| `/api/dashboard/` `automation_rate` | N/A | `0.4` |
| `/api/audit/summary` `automated_invoices` | `5` (`payment_scheduled + paid`; included 1 human-signed) | `4` |
| `/api/audit/summary` `automation_rate` | `0.5` | `0.4` |
| `/api/audit/summary` `human_review_invoices` | `3` (`awaiting_approval + needs_review`) | `3` (unchanged) |

## 5. Verification Output

### Backend `pytest`
Command: `cd backend && LLM_STUB=1 .venv/bin/python -m pytest -q`
Result (after final edits):
```text
90 passed in 32.67s
```
(86 baseline tests + 4 new tests in `backend/tests/test_metrics_consistency.py`).
Note: `LLM_STUB=1` uses the deterministic offline regex/classification stub for tests.

### Frontend Typecheck & Lint
Command: `cd frontend && npx tsc --noEmit && npm run lint`
Result (after final edits): exit code `0` (`eslint` clean, zero TypeScript errors).

### E2E Smoke Script (Port 8097, Fresh DB, `LLM_STUB=1`)
Backend started with `LLM_STUB=1 DATABASE_URL=sqlite:////tmp/invoiceflow_e2e_8097.db UPLOAD_DIR=/tmp/invoiceflow_e2e_uploads .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8097`.
Command: `env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8097`
Result:
```text
63/63 checks passed
All checks passed.
```
Note: `LLM_STUB=1` handles the well-formed sample PDFs in `backend/demo-data/sample_invoices/` and was used for API shape / pipeline smoke checks rather than real LLM PDF extraction.

### Browser Proof (`/usr/bin/python3` Playwright + Chromium)
Signed in via the `Daniel O'Keefe` demo-actor button on `/login` against Next.js dev (Turbopack CSS compilation, proxying `/api/*` to `http://127.0.0.1:8097`):
- `/` at `1440x900`: `scrollWidth=1440 <= innerWidth=1440`, definition sentence visible (`bodyTextHasDef=True`).
- `/` at `390x844`: `scrollWidth=390 <= innerWidth=390`, definition sentence visible (`bodyTextHasDef=True`).
- `/audit` at `1440x900`: `scrollWidth=1440 <= innerWidth=1440`, definition sentence visible (`bodyTextHasDef=True`).
- `/audit` at `390x844`: `scrollWidth=390 <= innerWidth=390`, definition sentence visible (`bodyTextHasDef=True`).
- Page errors: `[]`.

Screenshots saved at:
- `/home/hermes/.gemini/antigravity-cli/brain/548417da-7d3f-4c2d-92b6-6239bca3bf31/scratch/register-1440.png`
- `/home/hermes/.gemini/antigravity-cli/brain/548417da-7d3f-4c2d-92b6-6239bca3bf31/scratch/register-390.png`
- `/home/hermes/.gemini/antigravity-cli/brain/548417da-7d3f-4c2d-92b6-6239bca3bf31/scratch/audit-1440.png`
- `/home/hermes/.gemini/antigravity-cli/brain/548417da-7d3f-4c2d-92b6-6239bca3bf31/scratch/audit-390.png`
