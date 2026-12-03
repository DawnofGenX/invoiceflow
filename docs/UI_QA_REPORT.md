# InvoiceFlow Verification Round 7 — Authenticated Production Build

**GATE: PASS** (all 14 release-gate checks pass on `qa/verify7`, HEAD `00b250b`).

## 1. Scope & Build Under Test

- **Worktree / Branch / Commit:** `/home/hermes/invoiceflow-wt-verify7`, `qa/verify7`, HEAD `00b250b`
- **Date:** 2026-12-03
- **Backend:** FastAPI + Uvicorn on `http://127.0.0.1:8070` with real LLM provider keys (no `LLM_STUB`), fresh SQLite DB `qa7/run.db`, `UPLOAD_DIR=qa7/uploads`, `E2E_RESET_TOKEN=qa7-local`, `CORS_ORIGINS="http://localhost:3070,http://127.0.0.1:3070"`
- **Frontend:** Next.js `16.4.6` production build (`NEXT_PUBLIC_API_URL=""`, `NEXT_PRIVATE_OUTPUT_TRACE_ROOT=/home/hermes`, `API_PROXY_TARGET=http://127.0.0.1:8070` set at build and `npx next start -p 3070` runtime)
- **Demo Accounts Verified:** `maya.raman@invoiceflow.demo` (manager), `daniel.okeefe@invoiceflow.demo` (admin), `priya.nair@invoiceflow.demo` (admin), `auditor@invoiceflow.demo` (viewer)

## 2. Verification Summary

| # | Check | Measured Result | Verdict | Evidence |
|---|---|---|---|---|
| 1 | Unit suite | `99 passed in 42.76s` (`LLM_STUB=1` from `backend/`) | PASS | `docs/qa/round7/pytest.log` |
| 2 | End-to-end smoke | `64/64 checks passed` (63 core + `reset-e2e`) on fresh DB | PASS | `docs/qa/round7/e2e_smoke.log` |
| 3 | Accuracy integrity | Prod `40/40` dec, `232/240` fields, `45/45` rows; Gen `20/20`, `108/111` | PASS | `docs/qa/round7/scoreboard_prod_recheck.json`, `docs/qa/round7/scoreboard_gen_recheck.json` |
| 4 | Live pipeline under auth | `sample-clean.pdf` → `payment_scheduled`; `high_value_02.pdf` → `awaiting_approval` (9 stream rows each, 0 errors) | PASS | `docs/qa/round7/live_flow.json`, `docs/qa/round7/screens/upload-live-stream-1440.jpg` |
| 5 | Route gate & viewer | 6 unauth routes → `/login?next=…`; viewer `/upload` read-only (`0` file inputs); sign out → `/login` | PASS | `docs/qa/round7/metrics.json` |
| 6 | Approval authority | Maya blocked (`DUAL`); Daniel signs 1/2 (`pending`, `awaiting_approval`); dup disabled + API `409` | PASS | `docs/qa/round7/metrics.json` |
| 7 | Dual completion | Priya signs 2/2 → `payment_scheduled`; 3 `human` rows naming Daniel O'Keefe & Priya Nair | PASS | `docs/qa/round7/metrics.json`, `docs/qa/round7/screens/invoice-detail-1440.jpg` |
| 8 | Document preview | `<iframe src="blob:…">` renders, 0 console errors; API `200 application/pdf` auth / `401` unauth | PASS | `docs/qa/round7/metrics.json` |
| 9 | Vendors | 4 derived suppliers; `Nova Robotics LLC` marked `NEW` + verification notice; `/vendors?name=…` link works | PASS | `docs/qa/round7/metrics.json`, `docs/qa/round7/screens/vendors-1440.jpg` |
| 10 | Export (`/audit`) | `Register JSON` (6 invoices, parsed) + `Register PDF` (8,901 B, `%PDF-1.4`, 3 pages) | PASS | `docs/qa/round7/metrics.json` |
| 11 | Accessibility (`axe-core`) | `0` critical, `0` serious, `0` moderate, `0` minor across 7 routes × 3 widths (21 pairs) | PASS | `docs/qa/round7/axe/*.json.gz`, `docs/qa/round7/metrics.json` |
| 12 | Layout + console | `0/21` horizontal overflow (`scrollWidth == clientWidth`); `0/21` console/page errors | PASS | `docs/qa/round7/metrics.json` |
| 13 | Recorder contract | `scripts/record_demo.py --scenario register` → `scene_register.webm` (1.3M, 8.37s); frame OCRs as register | PASS | `docs/qa/round7/recorder.log`, `docs/qa/round7/recorder_ocr.txt`, `docs/qa/round7/screens/recorder-register-frame.jpg` |
| 14 | Visual review | `0` blocker, `0` serious, `6` polish items across 23 screenshots | PASS | `docs/qa/round7/screens/*.jpg` |

## 3. Accuracy Re-Score Details

Re-scoring stored corpora with `scripts/accuracy_score.py` (without re-uploading) reproduces the committed scoreboards identically (excluding `generated_at`):
- `raw_prod.json` vs `scoreboard_prod.json`: `40/40 (100.0%)` decisions (`20/20` scan, `20/20` text), `232/240 (96.7%)` fields (`122/126` scan, `110/114` text), `35/35` line-item docs, `45/45` line-item rows, `0` errors (`docs/qa/round7/accuracy_prod.log`).
- `generalization/raw.json` vs `generalization/scoreboard.json`: `20/20 (100.0%)` decisions (`8/8` scan, `12/12` text), `108/111 (97.3%)` fields (`48/49` scan, `60/62` text), `16/16` line-item docs, `20/20` line-item rows (`docs/qa/round7/accuracy_gen.log`).

## 4. Behavioral Notes (Recorded Without Modification)

- **Same-admin duplicate signature (`Check 6`):** After Daniel's 1/2 signature on `6e68d473-d3de-49cc-a094-4625d2d3ccb7` (`INV-2025-6012`), the UI disables `Approve` / `Reject / Void` (`can_current_user_decide: false`) and renders `"You already signed this decision"`. Sending `POST /api/approvals/bde45f7c-cce1-4cab-88a3-4819cb1b690e/decide` directly from Daniel's browser session returns HTTP `409` (`{"detail":"You already signed this decision"}`).
- **`/approvals` status filter wording (`Check 6`):** `/approvals` has **no** status filter control; it renders pending cards under `AUTHORISATION QUEUE / 2 PENDING` with `HELD` status tokens and `Resolved decisions` below, where `INV-2025-6012` appears and opens `/invoices/6e68d473-d3de-49cc-a094-4625d2d3ccb7`. Status filtering (`#filter-status` → `awaiting_approval` / `"Awaiting approval"`) lives on `/` (`Decision register`), which lists 2 matching rows including `INV-2025-6012` and opens the dossier via `Open dossier →`.
- **Viewer `/upload` & sign-out (`Check 5`):** Signed in as `auditor@invoiceflow.demo` (`viewer`), `/upload` renders `"Read-only authority / This role cannot intake documents"` with zero file inputs and no drop zone. Clicking `Sign out` redirects to `/login?next=…` because `AuthGate` attaches `?next=` concurrently when the session transitions to `anonymous`.
- **Recorder CLI flag (`Check 13`):** `scripts/record_demo.py` uses `--scenario register` (rather than `--scenes register`) and requires `API_PROXY_TARGET` at `next build` time for `/api/*` rewrites under `next start`.

## 5. Accessibility & Visual Analysis

- **`axe-core` WCAG 2.0/2.1 A/AA:** `0` critical, `0` serious, `0` moderate, `0` minor violations across all 21 route-width combinations (`/login`, `/`, `/upload`, `/approvals`, `/audit`, `/vendors`, `/invoices/<id>` × `390`, `834`, `1440`).
- **Layout & Console:** `0/21` horizontal document/body overflow; `0/21` console or page errors.
- **Visual Review (`0` BLOCKER, `0` SERIOUS, `6` POLISH):**
  1. `docs/qa/round7/screens/vendors-1440.jpg` (`EncodedLine` in supplier detail): `$19,600.00` wraps `.00` onto a second line inside the narrow `SETTLED` slot.
  2. `docs/qa/round7/screens/invoice-detail-1440.jpg` (`Source document` panel): `<iframe src="blob:…">` renders an empty white rectangle in headless Chromium without a PDF viewer plugin, though the blob PDF loads cleanly (`200`) and `Open` works.
  3. `docs/qa/round7/screens/home-834.jpg` (`Decision register` table): horizontal scroll clips mid-`DISPOSITION` badge with `AGE` off-screen and no scroll fade cue.
  4. `docs/qa/round7/screens/approvals-390.jpg` (`Resolved decisions` table): `overflow-x-auto` wrapper clips horizontally at 390px and lacks `role="region"` + `tabindex="0"` for keyboard scrolling.
  5. `docs/qa/round7/screens/audit-390.jpg` (`Vendor baseline` table): horizontal scroll at 390px cuts off `VALUE`, `LAST SEEN`, and `HISTORY` without a scroll cue.
  6. `docs/qa/round7/screens/upload-live-stream-1440.jpg` (`Live pipeline stream`): all 9 stream rows display second-granularity timestamps (`16:52:27`), obscuring sub-second durations until the Confirmation Slip prints.

## 6. Round 7b — the two polish fixes

Re-verified on `qa/verify7b` (HEAD `2d9dc5b`) against a fresh SQLite DB (`qa7b/run.db`, `UPLOAD_DIR=qa7b/uploads`) seeded via `POST /api/seed/` with `sample-high-value.pdf` (`$8,750.00`, `admin`) and `high_value_02.pdf` (`$12,600.00`, `dual`, approved by Daniel O'Keefe + Priya Nair so `Cobalt Logistics` shows `$19,600.00` settled / `$8,750.00` held and `/approvals` holds both 1 pending and 1 resolved row). Production Next.js build (`3071`) + FastAPI (`8071`, real LLM keys, no `LLM_STUB`), signed in as `daniel.okeefe@invoiceflow.demo`.

- **What changed (`2d9dc5b`):**
  1. `frontend/app/vendors/page.tsx`: wrapped `SETTLED` and `HELD` values in `<span className="num whitespace-nowrap">` with `w: 132` (up from `108`) inside `EncodedLine`.
  2. `frontend/app/approvals/page.tsx`: added `role="region"`, `aria-label="Resolved decisions, scrolls horizontally"`, and `tabIndex={0}` to the `Resolved decisions` `overflow-x-auto` table wrapper.
- **Measured numbers (`docs/qa/round7b/metrics.json`):**
  - **Vendors `EncodedLine` (`/vendors?name=Cobalt%20Logistics` at 390, 834, 1440):**
    - `SETTLED` (`$19,600.00`): flex-item value `<span>` (`display: block`) `clientHeight = 15` vs `lineHeight = 14.85px`, `scrollWidth = 70 == clientWidth = 70` inside `w: 132px` wrapper (`clientWidth = 132`, `scrollWidth = 132`); inner `whitespace-nowrap` `<span>` `offsetHeight = 14`, `getClientRects().length = 1` at all three widths (390, 834, 1440).
    - `HELD` (`$8,750.00`): flex-item value `<span>` (`display: block`) `clientHeight = 15` vs `lineHeight = 14.85px`, `scrollWidth = 63 == clientWidth = 63` inside `w: 132px` wrapper (`clientWidth = 132`, `scrollWidth = 132`); inner `whitespace-nowrap` `<span>` `offsetHeight = 14`, `getClientRects().length = 1` at all three widths (390, 834, 1440).
  - **Approvals resolved table scroll region (`/approvals` at 390, 834, 1440):**
    - Attributes identical across widths: `role="region"`, `aria-label="Resolved decisions, scrolls horizontally"`, `tabIndex === 0` (`tabindex="0"`), keyboard-focusable (`document.activeElement === wrapper` after `.focus()`).
    - At `390`: `scrollWidth = 780 > clientWidth = 356` (`overflowX: "auto"`); `ArrowRight` while focused scrolls `scrollLeft` from `0` to `40`.
    - At `834`: `scrollWidth = 800 == clientWidth = 800`. At `1440`: `scrollWidth = 1278 == clientWidth = 1278`.
  - **`axe-core` WCAG 2.0/2.1 A/AA (6 route × width pairs):** `0` critical, `0` serious, `0` moderate, `0` minor (`docs/qa/round7b/axe/*.json.gz`).
  - **Layout & Console (6 pairs):** `0/6` document/body horizontal overflow (`docSW == docCW`, `bodySW == bodyCW`); `0/6` console or page errors.
  - **Screenshot review (`docs/qa/round7b/screens/*.jpg`):** Round-7 polish item 1 (`$19,600.00` wrapping `.00`) and polish item 4 (`Resolved decisions` accessible scroll region) are visibly and functionally resolved; no new visual regressions observed.

ROUND 7b: PASS
