# InvoiceFlow UI & Release Gate QA Report

**GATE: PASS** (all 7 release-gate criteria pass on the current merged build `d445145`).

## 1. Scope & Build Under Test

- **Worktree / Commit:** `/home/hermes/invoiceflow-wt-verify5`, branch `qa/verify5`, HEAD `d445145`
- **Date:** 2026-12-02
- **Stack & Ports:**
  - Backend: FastAPI + Uvicorn (`LLM_STUB=1`, fresh SQLite `/tmp/verify5/run.db`), `http://127.0.0.1:8050`
  - Frontend: Next.js `16.4.6` (Turbopack, `NEXT_PUBLIC_API_URL=http://127.0.0.1:8050`, `NEXT_PRIVATE_OUTPUT_TRACE_ROOT=/home/hermes` so `@tailwindcss/turbopack` resolves symlinked `node_modules`), `http://localhost:3050`
- **Baseline Dataset (`qa/invoices.json`):** 10 invoices populated via `scripts/e2e_smoke.py` + `POST /api/seed/`:
  - `paid`: 3 (`Cobalt Logistics`, `Baker Manufacturing`, `Acme Industrial Supply`)
  - `payment_scheduled`: 2 (`Cobalt Logistics`, `Acme Industrial Supply`)
  - `needs_review`: 2 (`Acme Industrial Supply`)
  - `rejected`: 2 (empty vendor -> `Unread document`)
  - `awaiting_approval`: 1 (`0ec26cd7-305d-4abe-ac1a-46105304f04a`, `Nova Robotics LLC`, `INV-2024-101`, `$200.00`, rule `new_vendor_verification`)
  - Note: STEP 2c live `/upload` SSE tests ran after the 15 baseline route captures and appended `sample-new-vendor.pdf` records.
- **What changed since prior QA (`8d7d7c2` -> `d445145`):**
  - `92f3cc0`: moved the `AgentStream.tsx` sequence number outside the React state updater (a module-level `streamSeq`, taken before `setLines`) so each delivered event keeps one unique log key; this removed the StrictMode duplicate-key console errors during live SSE streaming.
  - `d445145`: prior QA report and gate evidence commit.

## 2. Method & Tooling

- **E2E smoke suite:** `env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8050` (`qa/e2e_smoke.log`)
- **Browser / DOM / Accessibility (`qa/verify_qa.py`, `qa/metrics.json`, `qa/extras.json`):** `/usr/bin/python3` Playwright Chromium headless across 5 routes (`/`, `/upload`, `/approvals`, `/audit`, `/invoices/0ec26cd7-305d-4abe-ac1a-46105304f04a`) x 3 viewport widths (`390x844`, `834x1080`, `1440x900`) = 15 combinations.
  - Wait condition: `networkidle` + `2500 ms`.
  - Design-system CSS token check: `getComputedStyle(document.documentElement).getPropertyValue('--paper') === '#fbfbf6'` verified on all 15 pairs.
  - `axe-core` (`frontend/node_modules/axe-core/axe.min.js`) with `{ runOnly: ['wcag2a','wcag2aa','wcag21a','wcag21aa'] }` saved to `qa/axe/<route>-<width>.json`.
- **Live SSE intake stream (`qa/stream.json`, `qa/screens/upload-confirmation-1440.png`):** Playwright Chromium at `1440x900` on `/upload`, attaching `sample-new-vendor.pdf`, clicking `"Intake 1 instrument"`, waiting 15s, and comparing wire `EventSource` `agent_event` count against `[role="log"] li` rows and console errors.
- **Accuracy re-score:** `backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/accuracy/raw_after.json --json /tmp/verify5/scoreboard_recheck.json` (`qa/scoreboard_recheck.json`).

## 3. Gate Results

| Criterion | Target | Measured | Verdict | Evidence |
|---|---|---|---|---|
| E2E smoke suite | 63/63 checks passed | 63/63 checks passed | PASS | `qa/e2e_smoke.log` |
| `axe-core` WCAG A/AA | 0 critical, 0 serious across 15 pairs | 0 critical, 0 serious (0 total violations across 15 pairs) | PASS | `qa/axe/*.json`, `qa/metrics.json` |
| Horizontal page overflow | 0/15 with `scrollWidth > clientWidth` | 0/15 (`doc` and `body` equal viewport width on all 15) | PASS | `qa/metrics.json` |
| Console / page app errors | 0 app errors (incl. live SSE stream) | 0 app errors on all 15 loads; 0 errors (0 duplicate-key warnings) on live `/upload` SSE | PASS | `qa/metrics.json`, `qa/stream.json` |
| Accuracy decisions | >= 90%, matches report | 40/40 (100.0%) | PASS | `qa/scoreboard_recheck.json` |
| Accuracy fields | >= 95%, matches report | 232/240 (96.7%) | PASS | `qa/scoreboard_recheck.json` |
| Visual defects | 0 BLOCKER, 0 SERIOUS | 0 BLOCKER, 0 SERIOUS, 3 POLISH | PASS | `qa/screens/*.png` |
| STEP 2b defects (1-13) | 13/13 pass | 13/13 pass | PASS | `qa/metrics.json`, `qa/extras.json`, `qa/stream.json` |

### 3.1 STEP 2 DOM Claims (Measured)

1. **Money column alignment (`/` at 1440):** 10/10 cells have `textAlign: "right"`, `fontVariantNumeric: "tabular-nums"`, and identical `right = 475` (`qa/metrics.json`).
2. **Confidence bar geometry (`/` at 1440):** 10/10 tracks share `left = 715` and `width = 40` (`qa/metrics.json`).
3. **Vendor truncation (`/` at 1440):** 0/10 vendor cells truncated (`197 <= 197` on all 10 rows; `qa/metrics.json`).
4. **Detail `REASONING` `<th>` width (`/invoices/<id>`):** `240px` at 390, `240px` at 834, `497.91px` at 1440 (`>= 240px` at all widths; `qa/extras.json`).
5. **`role="region"` scroll wrappers:** All 4 scroll wrappers (`Decision lines, scrolls vertically`, `Line items, scrolls horizontally`, `Full audit register, scrolls horizontally`, `Vendor baseline, scrolls horizontally`) have `tabindex="0"` and computed `overflowX: "auto"` / `overflowY: "auto"` (`qa/metrics.json`). (Two non-scrolling semantic diagram landmarks — `Pipeline route for this instrument` and `Pending approval amounts plotted on policy threshold ladder` — use `role="region"` with `overflow: visible` and no `tabindex`.)
6. **Audit timestamps (`/audit`):** 0 `AM/PM` matches; 24-hour `HH:MM:SS` verified (`09:15:18`; `qa/extras.json`).
7. **Mobile filter disclosure (`/` at 390):** Visible search input (`272x34px`) and `<details>` with summary `"Filters"` (`open: false`; `qa/metrics.json`).
8. **Upload dropzone accessible name (`/upload` at 1440):** `role="button"` uses visible text (`ariaLabel: null`, `ariaLabelledBy: null`; `qa/metrics.json`).
9. **Register panel vs aside extent (`/` at 1440):** Main panel and aside both measure `top: 351.73`, `bottom: 1056.08`, `height: 704.34` (`qa/metrics.json`).
10. **Approvals cards (`/approvals` at 1440):** No `"Threshold figure"` row (`hasThresholdFigure: false`); no duplicated prose sentences (`repeatedSentences: []`; `qa/metrics.json`).
11. **Detail decision-lines & hero seal (`/invoices/<id>`):** Decision-lines region scrolls vertically (`912 > 420` at 390, `558 > 420` at 834, `650 > 420` at 1440); hero seal `Decision seal SYVMN7` has `tabindex="0"`, receives `.focus()`, and renders `2px solid rgb(29, 77, 67)` outline (`qa/extras.json`).

### 3.2 STEP 2b Regression Checks (1-13)

| # | Defect check | Measured result | Verdict |
|---|---|---|---|
| 1 | Register `RULE TRACE` `new_vendor_verification` full token, wraps only at `_` | `text="new_vendor_verification"`, `144 <= 144`, lines `["new_vendor_", "verification"]` | PASS |
| 2 | Register `DISPOSITION` badges fit inside cell content box (`right <= 919`) | 10/10 fit (`SCHEDULED`: `94 <= 94`, `badgeRight=914.92 <= 919`) | PASS |
| 3 | Detail & ConfirmationSlip rule tokens not ellipsized; `EncodedLine` full token | Detail `RULE new_vendor_verification` (`199<=199`, `clip`); Upload `RULE validation_failed` (`517<=517`, `clip`) | PASS |
| 4 | Hero seal is only `svg[role="img"]` with `tabindex="0"`, outline >= 2px; row seals no `tabindex` | Detail: `1/21` `svg[role="img"]` has `tabindex="0"`, `outlineWidth="2px"`; Home: `0/25` have `tabindex` | PASS |
| 5 | Consistent `"Unread document"` fallback across all routes | 13/13 matches across `/` and `/audit` are exact `"Unread document"` | PASS |
| 6 | `/audit` at 390 `#audit-invoice-select` >= 180px wide, no chevron collision | `width = 234.19px >= 180`, selected label `"0C8B03D8 · Unread document · $0.00"` | PASS |
| 7 | `docs/ACCURACY_REPORT.md` states `63/63` e2e steps | Line 200 states `Browser e2e smoke: 63/63 steps.` (`has_64: false`) | PASS |
| 8 | Grep rendered text across all 5 routes for `Unread` / `unread` | 13/13 matches are exact `"Unread document"` (0 bare/lowercase/vendor variants) | PASS |
| 9 | No rule token or stage detail behind `text-overflow: ellipsis` | 0 clipped ellipsis elements or ellipsis elements containing `_` across all 15 pairs | PASS |
| 10 | `/audit` `#audit-invoice-select` computed `padding-right >= 24px` at 390 | `paddingRight = 28px` across 390, 834, 1440 | PASS |
| 11 | At 390 header pipeline strip middot separators have `display: none` | 4/4 separator spans have `display: none` on all 5 routes at 390 | PASS |
| 12 | `/audit` `BarRow` labels `scrollWidth <= clientWidth` and `text-overflow !== 'ellipsis'` | 16/16 BarRow labels at 390/834/1440 have `190 <= 190`, `textOverflow: "clip"` | PASS |
| 13 | Live `/upload` SSE stream renders with 0 console/key errors and 1:1 event count | 0 console errors, 0 page errors, 7 wire SSE events = 7 unique `[role="log"] li` rows | PASS |

## 4. Per-Route Findings

- **`/` (Decision register):** `qa/screens/home-390.png`, `qa/screens/home-834.png`, `qa/screens/home-1440.png`
  - 390 renders stacked cards with search input (`272x34px`) and collapsed `<details> Filters`; 834 scrolls the register table inside its `overflow-x-auto` wrapper (`doc=834/834`); 1440 aligns register and Confirmation Slip panel heights identically (`704.34px`).
- **`/upload` (Intake desk):** `qa/screens/upload-390.png`, `qa/screens/upload-834.png`, `qa/screens/upload-1440.png`, `qa/screens/upload-confirmation-1440.png`
  - Dropzone, staged file card, live pipeline stream (`07 events`, `COMPLETE`, zero console/React-key errors), and stamped `ConfirmationSlip` (`RULE validation_failed` in full) render cleanly.
- **`/approvals` (Approval desk):** `qa/screens/approvals-390.png`, `qa/screens/approvals-834.png`, `qa/screens/approvals-1440.png`
  - Threshold ladder plots `$200.00` inside `AUTO (< $500)`; `Nova Robotics LLC` card renders `new_vendor_verification` in full (wrapping cleanly at `_` in `EncodedLine` at 390px) above `Resolved decisions`.
- **`/audit` (Transparency report):** `qa/screens/audit-390.png`, `qa/screens/audit-834.png`, `qa/screens/audit-1440.png`
  - KPI strip (`51` decisions, `50%` automation, `98.8%` avg confidence, `0` low confidence), `Decision mix`, `Rules that fired` (no label clipping), `Decisions by agent`, 24-hour audit trail (`09:15:18`), and horizontally scrollable `Vendor baseline` table all pass without page overflow.
- **`/invoices/0ec26cd7-305d-4abe-ac1a-46105304f04a` (Instrument dossier):** `qa/screens/invoice-detail-390.png`, `qa/screens/invoice-detail-834.png`, `qa/screens/invoice-detail-1440.png`
  - Hero card, focusable Guilloche seal `SYVMN7`, 5-stage pipeline route, extracted fields, collapsible OCR source text, scrollable 9-line Confirmation Slip, line items, validation controls, and full audit register render cleanly across all widths.

## 5. Accessibility Detail

- **`axe-core` WCAG 2.0/2.1 A/AA:** **0 violations** (0 critical, 0 serious, 0 moderate, 0 minor) across all 15 route-width combinations (`qa/axe/*.json`).
- **Header nav bounding boxes at 390:** 0 pairwise overlaps across all 5 routes (`qa/metrics.json`).
- **Keyboard & focus:** Only the detail hero seal (`svg[role="img"]` `Decision seal SYVMN7`) has `tabindex="0"` (`1/21` on detail, `0/25` on home), takes `.focus()`, and displays `2px solid rgb(29, 77, 67)` outline. All 4 scroll wrappers expose `role="region"` and `tabindex="0"`.

## 6. Visual Analysis

Across all 16 captured screenshots, the security-print document-control design (`#fbfbf6` paper on `#e8efe6` ground, `#1d4d43` structural green, tabular numerals, engraved Guilloche seals) reads as one coherent ledger system with clear hierarchy and semantic seals. No alignment, overlap, clipping, or functional blockers/serious defects were found.

**Defects by severity:**
- **BLOCKER:** 0
- **SERIOUS:** 0
- **POLISH (3 items):**
  1. **Detail hero `CONTROLLING DECISION` near-duplicate copy** (`qa/screens/invoice-detail-1440.png`, `qa/screens/invoice-detail-834.png`, `qa/screens/invoice-detail-390.png`): bold summary `"New vendor requires manual verification before payment can be scheduled."` sits directly above `"New vendor 'Nova Robotics LLC' requires manual verification before payment"`.
  2. **`/audit` 390px `<select>` trailing decimal clip** (`qa/screens/audit-390.png`): `#audit-invoice-select` (`width: 234.19px`, `paddingRight: 28px`) clears the chevron cleanly, but the native `<select>` clips `"0C8B03D8 · Unread document · $0.00"` after `"$0"`.
  3. **Detail 1440px asymmetric two-column tail** (`qa/screens/invoice-detail-1440.png`): the right-column Confirmation Slip ends ~20px lower than the left-column `Source text (OCR)` card, leaving a small ground band beneath the left column.

## 7. Accuracy Re-Score vs `docs/ACCURACY_REPORT.md`

Re-scoring `backend/demo-data/accuracy/raw_after.json` (40 documents) with `scripts/accuracy_score.py` -> `qa/scoreboard_recheck.json`:

| Metric | `docs/ACCURACY_REPORT.md` | Re-scored (`qa/scoreboard_recheck.json`) | Agreement |
|---|---|---|---|
| Decision accuracy (overall) | 40 / 40 = 100 % | 40 / 40 (100.0%) | Exact match |
| Decision by type (scan / text) | 20/20 / 20/20 | 20/20 / 20/20 | Exact match |
| Field exact-match (overall) | 232 / 240 = 96.7 % | 232 / 240 (96.7%) | Exact match |
| Field by type (scan / text) | 96.8 % / 96.5 % | 122/126 (96.8%) / 110/114 (96.5%) | Exact match |
| `due_date` / `tax_amount` / `invoice_date` | 29/35 / 4/5 / 34/35 | 29/35 (82.9%) / 4/5 (80.0%) / 34/35 (97.1%) | Exact match |
| Line items (docs / rows) | 35/35 / 45/45 | 35/35 / 45/45 | Exact match |

**Disagreements:** None (0 discrepancies across headline, per-class, and per-field tables).

## 8. Reproduce

```bash
# 1. Start backend (port 8050) and Turbopack frontend (port 3050)
mkdir -p /tmp/verify5
cd /home/hermes/invoiceflow-wt-verify5/backend
env -u http_proxy -u https_proxy LLM_STUB=1 DATABASE_URL=sqlite:////tmp/verify5/run.db \
  CORS_ORIGINS="http://localhost:3050,http://127.0.0.1:3050" \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8050 &

cd /home/hermes/invoiceflow-wt-verify5/frontend
env -u http_proxy -u https_proxy NEXT_PRIVATE_OUTPUT_TRACE_ROOT=/home/hermes \
  NEXT_PUBLIC_API_URL=http://127.0.0.1:8050 npx next dev -p 3050 &

# 2. Populate data & run smoke suite
cd /home/hermes/invoiceflow-wt-verify5
env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8050 | tee qa/e2e_smoke.log
env -u http_proxy -u https_proxy curl -s -X POST http://127.0.0.1:8050/api/seed/
env -u http_proxy -u https_proxy curl -sL http://127.0.0.1:8050/api/invoices/ > qa/invoices.json

# 3. Run Playwright + axe-core + DOM + SSE stream checks and accuracy re-score
env -u http_proxy -u https_proxy /usr/bin/python3 qa/verify_qa.py
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/accuracy/raw_after.json --json /tmp/verify5/scoreboard_recheck.json
cp /tmp/verify5/scoreboard_recheck.json qa/scoreboard_recheck.json
```

## 9. Residual Risks & Recommended Next Fixes (Ranked)

1. **Deduplicate hero `CONTROLLING DECISION` rationale on `/invoices/[id]`:** Suppress the audit-entry subtitle in `CONTROLLING DECISION` when it repeats the decoded rule summary (`qa/screens/invoice-detail-1440.png`).
2. **Shorten `#audit-invoice-select` option label on narrow viewports:** Trim `"0C8B03D8 · Unread document · $0.00"` or widen the select row at 390px so `.00` is not clipped inside the native control (`qa/screens/audit-390.png`).
3. **Align detail two-column tail height on desktop:** Match or balance the left-column `Source text (OCR)` and right-column `ConfirmationSlip` heights at 1440px (`qa/screens/invoice-detail-1440.png`).
4. **Worktree `turbopack.root` ergonomics:** Running `next dev` from a git worktree whose `node_modules` is symlinked outside the worktree requires `NEXT_PRIVATE_OUTPUT_TRACE_ROOT` unless `turbopack.root` is configured.
