# InvoiceFlow UI & Release Gate QA Report

**GATE: PASS** (all 7 release-gate criteria pass on the current merged build `8d7d7c2`).

## 1. Scope & Build Under Test

- **Worktree / Commit:** `/home/hermes/invoiceflow-wt-verify4`, branch `qa/verify4`, HEAD `8d7d7c2f68287f1cbb30ee46e9bccba1383a7874`
- **Date:** 2026-12-02
- **Stack & Ports:**
  - Backend: FastAPI + Uvicorn (`LLM_STUB=1`, fresh SQLite `/tmp/invoiceflow-verify4/run.db`), `http://127.0.0.1:8046`
  - Frontend: Next.js `16.4.6` (Turbopack, `NEXT_PUBLIC_API_URL=http://127.0.0.1:8046`, `NEXT_PRIVATE_OUTPUT_TRACE_ROOT=/home/hermes` so `@tailwindcss/turbopack` resolves symlinked `node_modules`), `http://localhost:3046`
- **Dataset (`qa/invoices.json`):** 10 invoices populated via `scripts/e2e_smoke.py` + `POST /api/seed/`:
  - `paid`: 3 (`Cobalt Logistics`, `Baker Manufacturing`, `Acme Industrial Supply`)
  - `payment_scheduled`: 2 (`Cobalt Logistics`, `Acme Industrial Supply`)
  - `needs_review`: 2 (`Acme Industrial Supply`)
  - `rejected`: 2 (empty vendor -> `Unread document`)
  - `awaiting_approval`: 1 (`ea70d819-69a3-4bae-ac7d-bdf404b408a8`, `Nova Robotics LLC`, `INV-2024-101`, `$200.00`, rule `new_vendor_verification`)
- **What changed since prior QA (`39ab419`):**
  - `6013e27`: wrapped rule tokens at word boundaries, unified unread copy, made detail hero seal focusable, aligned `docs/ACCURACY_REPORT.md` smoke count (`63/63`).
  - `3186b31`: broke rule tokens at underscores in `EncodedLine`, unified remaining `Unread document` fallbacks, widened `DISPOSITION` column to fit `SCHEDULED`.
  - `8d7d7c2`: wrapped `/audit` `BarRow` rule labels instead of ellipsis, added chevron `padding-right` on `#audit-invoice-select`, hid header pipeline strip separators (`U+00B7` middot) below `sm`.

## 2. Method & Tooling

- **E2E smoke suite:** `env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8046` (`qa/e2e_smoke.log`)
- **Browser / DOM / Accessibility (`qa/verify_qa.py`, `qa/extras.json`):** `/usr/bin/python3` Playwright Chromium headless across 5 routes (`/`, `/upload`, `/approvals`, `/audit`, `/invoices/ea70d819-69a3-4bae-ac7d-bdf404b408a8`) x 3 viewport widths (`390`, `834`, `1440`) = 15 combinations (`qa/metrics.json`).
  - Wait condition: `networkidle` + `2500 ms`.
  - Design-system CSS check: `getComputedStyle(document.documentElement).getPropertyValue('--paper') === '#fbfbf6'` on all 15 pairs.
  - `axe-core` (`frontend/node_modules/axe-core/axe.min.js`) with `{ runOnly: ['wcag2a','wcag2aa','wcag21a','wcag21aa'] }` saved to `qa/axe/<route>-<width>.json`.
- **Accuracy re-score:** `backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/accuracy/raw_after.json --json qa/scoreboard_recheck.json`

## 3. Gate Results

| Criterion | Target | Measured | Verdict | Evidence |
|---|---|---|---|---|
| E2E smoke suite | 63/63 checks passed | 63/63 checks passed | PASS | `qa/e2e_smoke.log` |
| `axe-core` WCAG A/AA | 0 critical, 0 serious across 15 pairs | 0 critical, 0 serious (0 total violations across 15 pairs) | PASS | `qa/axe/*.json`, `qa/metrics.json` |
| Horizontal page overflow | 0/15 with `scrollWidth > clientWidth` | 0/15 (`doc` and `body` equal viewport width on all 15) | PASS | `qa/metrics.json` |
| Console / page app errors | 0 app errors across 15 loads | 0 app errors (0 dev HMR errors on 15 loads; see Section 6 and Section 9 for `/upload` SSE note) | PASS | `qa/metrics.json` |
| Accuracy decisions | >= 90%, matches report | 40/40 (100.0%) | PASS | `qa/scoreboard_recheck.json` |
| Accuracy fields | >= 95%, matches report | 232/240 (96.7%) | PASS | `qa/scoreboard_recheck.json` |
| Visual defects | 0 BLOCKER, 0 SERIOUS | 0 BLOCKER, 0 SERIOUS, 4 POLISH | PASS | `qa/screens/*.png` |
| STEP 2b defects (1-12) | 12/12 pass | 12/12 pass | PASS | `qa/metrics.json`, `qa/extras.json` |

### 3.1 STEP 2 DOM Claims (Measured)

1. **Money column alignment (`/` at 1440):** 10/10 cells have `text-align: right`, `font-variant-numeric: tabular-nums`, and identical `targetRight = 475` (`qa/metrics.json`).
2. **Confidence bar geometry (`/` at 1440):** 10/10 tracks share `left = 715` and `width = 40` (`qa/metrics.json`).
3. **Vendor truncation (`/` at 1440):** 0/10 vendor cells have `scrollWidth > clientWidth` (`qa/metrics.json`).
4. **Detail `REASONING` `<th>` width (`/invoices/<id>`):** `240px` at 390, `240px` at 834, `497.91px` at 1440 (`>= 240px` at all widths; `qa/metrics.json`).
5. **`role="region"` scroll wrappers:** Every scroll region across all routes has `tabindex="0"` and computed `overflow-x: auto` / `overflow-y: auto` (`qa/metrics.json`).
6. **Audit timestamps (`/audit`):** 0 `AM/PM` matches; 24-hour `HH:MM:SS` verified (`08:58:28`; `qa/metrics.json`).
7. **Mobile filter disclosure (`/` at 390):** Visible search input (`272x34px`) and `<details>` with summary `"Filters"` present (`qa/metrics.json`).
8. **Upload dropzone accessible name (`/upload` at 1440):** `role="button"` uses visible text (`aria-label: null`, `aria-labelledby: null`; `qa/metrics.json`).
9. **Register panel vs aside extent (`/` at 1440):** Main panel and aside both `top: 351.73`, `bottom: 1056.08`, `height: 704.34` (`qa/metrics.json`).
10. **Approvals cards (`/approvals` at 1440):** No `"Threshold figure"` row (`hasThresholdFigure: false`); no duplicated prose sentences (`qa/metrics.json`, `qa/extras.json`).
11. **Detail decision-lines & hero seal (`/invoices/<id>`):** Decision-lines region scrolls vertically (`scrollHeight > clientHeight`: `912 > 420` at 390, `558 > 420` at 834, `650 > 420` at 1440); hero seal `Decision seal TQD5M5` is keyboard focusable (`tabSteps: 20`) with `outline: 2px solid rgb(29, 77, 67)` (`qa/metrics.json`).

### 3.2 STEP 2b Regression Checks (1-12)

| # | Defect check | Measured result | Verdict |
|---|---|---|---|
| 1 | Register `RULE TRACE` `new_vendor_verification` full token, wraps only at `_` | `text="new_vendor_verification"`, `scrollWidth=144 <= clientWidth=144`, lines `['new_vendor_', 'verification']` | PASS |
| 2 | Register `DISPOSITION` badges fit inside cell content box (`right <= 919`) | 10/10 fit (`SCHEDULED`: `badgeScrollWidth=94 <= 94`, `badgeRight=914.92 <= 919`) | PASS |
| 3 | Detail & ConfirmationSlip rule tokens not ellipsized; `EncodedLine` shows full token | Detail & `/upload` slip `textOverflow='clip'`, `clipped=false`; `EncodedLine` renders full `new_vendor_verification` / `validation_failed` | PASS |
| 4 | Hero seal is only `svg[role="img"]` with `tabindex="0"`, focus outline >= 2px; row seals no `tabindex` | Detail: `1/21` `svg[role="img"]` has `tabindex="0"`, `outlineWidth="2px"`; Home: `0/25` `svg[role="img"]` have `tabindex` | PASS |
| 5 | Consistent `"Unread document"` fallback across all routes | All matches across `/` and `/audit` are `"Unread document"` | PASS |
| 6 | `/audit` at 390 `#audit-invoice-select` >= 180px wide, no chevron collision | `width = 234.19px >= 180`, selected label readable (`6D4D377A | Unread document | $0.00` with middot separators) | PASS |
| 7 | `docs/ACCURACY_REPORT.md` states `63/63` e2e steps | Line 200 states `Browser e2e smoke: 63/63 steps.` | PASS |
| 8 | Grep rendered text across all 5 routes for `Unread` / `unread` | 100% of matches are exact `"Unread document"` (0 bare/lowercase/vendor variants) | PASS |
| 9 | No rule token or stage detail behind `text-overflow: ellipsis` | 0 clipped ellipsis elements or ellipsis elements containing `_` across all 15 pairs | PASS |
| 10 | `/audit` `#audit-invoice-select` computed `padding-right >= 24px` at 390 | `paddingRight = 28px` across 390, 834, 1440 | PASS |
| 11 | At 390 header pipeline strip middot (`U+00B7`) separators have `display: none` | 4/4 separator spans have `display: none` on all 5 routes at 390 | PASS |
| 12 | `/audit` `BarRow` labels `scrollWidth <= clientWidth` and `text-overflow !== 'ellipsis'` | 16/16 BarRow labels at 390/834/1440 have `190 <= 190`, `textOverflow: 'clip'` | PASS |

## 4. Per-Route Findings

- **`/` (Decision register):** `qa/screens/home-390.png`, `qa/screens/home-834.png`, `qa/screens/home-1440.png`
  - 390 renders stacked cards with search input + collapsed `<details> Filters`; 834 scrolls the 920px-min-width table inside its `overflow-x-auto` wrapper cleanly (`doc=834/834`); 1440 aligns register and Confirmation Slip panel heights identically (`704.34px`).
- **`/upload` (Intake desk):** `qa/screens/upload-390.png`, `qa/screens/upload-834.png`, `qa/screens/upload-1440.png`, plus post-submit `qa/screens/upload-confirmation-1440.png`
  - Dropzone, staged file card, live pipeline stream, and stamped Confirmation Slip render cleanly; `ConfirmationSlip` displays `validation_failed` in full inside `EncodedLine` (`qa/extras.json`).
- **`/approvals` (Approval desk):** `qa/screens/approvals-390.png`, `qa/screens/approvals-834.png`, `qa/screens/approvals-1440.png`
  - Threshold ladder plots the `$200.00` pending item in the `AUTO (< $500)` band; `Nova Robotics LLC` card renders `new_vendor_verification` in full (wrapping cleanly at `_` at 390px) alongside the resolved decisions ledger.
- **`/audit` (Transparency report):** `qa/screens/audit-390.png`, `qa/screens/audit-834.png`, `qa/screens/audit-1440.png`
  - KPI strip (`51` decisions, `50%` automation, `98.8%` avg confidence, `0` low confidence), `Decision mix` bar, `Rules that fired`, `Decisions by agent`, 24-hour audit trail, and horizontally scrollable `Vendor baseline` table all pass without overflow or label clipping.
- **`/invoices/ea70d819-69a3-4bae-ac7d-bdf404b408a8` (Instrument dossier):** `qa/screens/invoice-detail-390.png`, `qa/screens/invoice-detail-834.png`, `qa/screens/invoice-detail-1440.png`
  - Hero card, focusable Guilloche seal `TQD5M5`, 5-stage pipeline route, extracted fields, collapsible OCR source text, Confirmation Slip with scrollable 9-line decision log, line items, validation controls, and full audit register render cleanly across all widths.

## 5. Accessibility Detail

- **`axe-core` WCAG 2.0/2.1 A/AA:** **0 violations** (0 critical, 0 serious, 0 moderate, 0 minor) across all 15 route-width combinations (`qa/axe/*.json`).
- **Header nav bounding boxes at 390:** 0 pairwise overlaps across all 5 routes (`qa/metrics.json`).
- **Keyboard & focus:** Only the detail hero seal (`svg[role="img"]` `Decision seal TQD5M5`) has `tabindex="0"`; reachable via 20 `Tab` presses with visible `2px solid rgb(29, 77, 67)` focus outline. All 6 scroll wrappers expose `role="region"` and `tabindex="0"`.

## 6. Visual Analysis

Across all 15 captured screenshots, the "Security-Print Document Control" system (`#FBFBF6` safety paper on `#E8EFE6` ground, `#1D4D43` structural green, tabular numerals, engraved Guilloche seals) reads as a single coherent instrument-control ledger. Hierarchy is clear, seals carry encoded semantic codes rather than decorative noise, and no alignment, overlap, or clipping blockers/serious defects were observed.

**Defects by severity:**
- **BLOCKER:** 0
- **SERIOUS:** 0
- **POLISH (4 items):**
  1. **Interactive `/upload` SSE duplicate React key in dev mode** (`qa/screens/upload-confirmation-1440.png`, `frontend/components/AgentStream.tsx:54-76`): Clicking `"Intake 1 instrument"` triggers Next.js dev overlay `2 Issues` (`Encountered two children with the same key, 6` logged to console) because `countRef.current = 0` resets on StrictMode remount without clearing `lines`. All 7 stream events still render cleanly in the DOM.
  2. **Detail hero decision copy near-duplicate** (`qa/screens/invoice-detail-1440.png`): `CONTROLLING DECISION` prints `"New vendor requires manual verification before payment can be scheduled."` directly above `"New vendor 'Nova Robotics LLC' requires manual verification before payment"`.
  3. **`/audit` 390px `<select>` trailing decimal clip** (`qa/screens/audit-390.png`): `#audit-invoice-select` (`width: 234.19px`, `paddingRight: 28px`) clears the chevron cleanly, but the native `<select>` truncates the trailing `.00` on `"6D4D377A / Unread document / $0.00"` (middot-delimited, `$0` visible).
  4. **Detail 1440px asymmetric two-column tail** (`qa/screens/invoice-detail-1440.png`): The right-column Confirmation Slip ends ~20px lower than the left-column `Source text (OCR)` card, leaving a small ground band beneath the left column.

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

**Disagreements:** None (0 discrepancies across headline and per-class/per-field tables).

## 8. Reproduce

```bash
# 1. Start backend (port 8046) and Turbopack frontend (port 3046)
cd /home/hermes/invoiceflow-wt-verify4/backend
env -u http_proxy -u https_proxy LLM_STUB=1 DATABASE_URL=sqlite:////tmp/invoiceflow-verify4/run.db \
  CORS_ORIGINS="http://localhost:3046,http://127.0.0.1:3046" \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8046 &

cd /home/hermes/invoiceflow-wt-verify4/frontend
env -u http_proxy -u https_proxy NEXT_PRIVATE_OUTPUT_TRACE_ROOT=/home/hermes \
  NEXT_PUBLIC_API_URL=http://127.0.0.1:8046 npx next dev -p 3046 &

# 2. Populate data & run smoke suite
cd /home/hermes/invoiceflow-wt-verify4
env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8046
env -u http_proxy -u https_proxy curl -s -X POST http://127.0.0.1:8046/api/seed/
env -u http_proxy -u https_proxy curl -sL http://127.0.0.1:8046/api/invoices/ > qa/invoices.json

# 3. Run Playwright + axe-core + DOM checks and accuracy re-score
env -u http_proxy -u https_proxy /usr/bin/python3 qa/verify_qa.py
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/accuracy/raw_after.json --json qa/scoreboard_recheck.json
```

## 9. Residual Risks & Recommended Next Fixes (Ranked)

1. **Reset `lines` on `invoiceId` change / StrictMode remount in `AgentStream.tsx`:** Call `setLines([])` inside the `useEffect` setup (or key by `${ev.type}:${ev.agent}:${ev.action}:${countRef.current}`) so SSE streaming does not trigger React duplicate-key console errors during dev/StrictMode.
2. **Deduplicate hero decision rationale on `/invoices/[id]`:** Suppress the audit-entry subtitle in `CONTROLLING DECISION` when it conveys the same sentence as the decoded rule summary.
3. **Abbreviate `#audit-invoice-select` option format on narrow viewports (or widen container):** Shorten `6D4D377A / Unread document / $0.00` (middot-delimited) or remove the fixed `10px` right margin on the label at 390px so `$0.00` does not lose `.00` inside the native select box.
4. **Worktree `turbopack.root` ergonomics:** Running `next dev` from a git worktree whose `node_modules` is symlinked outside the worktree requires `NEXT_PRIVATE_OUTPUT_TRACE_ROOT` unless `turbopack.root` is configured when needed.
