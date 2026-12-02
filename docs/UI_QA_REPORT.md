# InvoiceFlow UI & Release Gate QA Report

**GATE: PASS** (all release-gate criteria pass on merged build `31a777b`).

## 1. Scope & Build Under Test

- **Worktree / Branch / Commit:** `/home/hermes/invoiceflow-wt-verify6`, branch `docs/qa/verify6`, HEAD `31a777b`
- **Date:** 2026-12-02
- **Stack & Ports:**
  - Backend: FastAPI + Uvicorn (`LLM_STUB=1`, SQLite `/tmp/verify6/run.db`), `http://127.0.0.1:8060`
  - Frontend: Next.js `16.4.6` (Turbopack, `NEXT_PUBLIC_API_URL=http://127.0.0.1:8060`, `NEXT_PRIVATE_OUTPUT_TRACE_ROOT=/home/hermes`, fresh `frontend/.next`), `http://localhost:3060`
- **Baseline Dataset (`docs/qa/invoices.json`):** 10 invoices populated via `scripts/e2e_smoke.py` + `POST /api/seed/`:
  - `paid`: 3 (`Cobalt Logistics`, `Baker Manufacturing`, `Acme Industrial Supply`)
  - `payment_scheduled`: 2 (`Cobalt Logistics`, `Acme Industrial Supply`)
  - `needs_review`: 2 (`Acme Industrial Supply`)
  - `rejected`: 2 (empty vendor -> `Unread document`)
  - `awaiting_approval`: 1 (`e29f3565-227e-4b0c-81e4-b4cf2050390e`, `Nova Robotics LLC`, `INV-2024-101`, `$200.00`, rule `new_vendor_verification`)
  - Note: STEP 2b live `/upload` SSE test ran after the 15 baseline captures and appended one `sample-new-vendor.pdf` record.
- **What changed since prior QA (`d445145` -> `31a777b`):**
  - `62aa864`: prior QA gate refresh on the SSE key fix.
  - `374c80f`: deduplicated hero `CONTROLLING DECISION` copy (`resolveRuleTraceDisplay`), capped `#audit-invoice-select` vendor text (`instrumentOptionLabel`) and widened mobile select (`w-full`), and flex-aligned detail two-column tail height (`Source text (OCR)` `flex-1`).
  - `31a777b`: tax-arithmetic reconciliation (`tax_not_applied_to_total`), document due-date resolution (`document` / `document_text` / `terms_net_N`), and 20-doc generalization corpus (`raw_v4.json`, `generalization/raw.json`).

## 2. Method & Tooling

- **E2E smoke suite:** `env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8060` (`docs/qa/e2e_smoke.log`).
- **Browser / DOM / Accessibility (`docs/qa/verify_gate.py`, `docs/qa/metrics.json`, `docs/qa/extras.json`, `docs/qa/polish_extra.json`):** `/usr/bin/python3` Playwright Chromium headless across 5 routes (`/`, `/upload`, `/approvals`, `/audit`, `/invoices/e29f3565-227e-4b0c-81e4-b4cf2050390e`) x 3 widths (`390x844`, `834x1080`, `1440x900`) = 15 pairs.
  - Wait condition: `networkidle` + `2500 ms`.
  - Token check: `getComputedStyle(document.documentElement).getPropertyValue('--paper') === '#fbfbf6'` verified across all 15 pairs.
  - `axe-core` (`frontend/node_modules/axe-core/axe.min.js`) with `{ runOnly: ['wcag2a','wcag2aa','wcag21a','wcag21aa'] }` saved per pair under `docs/qa/axe/<route>-<width>.json` — stored gzipped (`*.json.gz`), readable with `zcat`.
- **Live SSE intake stream (`docs/qa/stream.json`, `docs/qa/screens/upload-confirmation-1440.png`):** Playwright Chromium at `1440x900` on `/upload`, attaching `sample-new-vendor.pdf`, clicking `"Intake 1 instrument"`, waiting 15 s, collecting console errors and `[role="log"] li` rows.
- **Accuracy re-scores & honesty checks:** `scripts/accuracy_score.py` on `raw_v4.json`, `generalization/raw.json`, and `generalization/raw_v1_firstdraw.json` (`docs/qa/scoreboard_*.json`), plus `pdftotext -layout` / `tesseract` verification on the 6 silent due-date docs and `scans/gen_math_04.png`.

## 3. Gate Results

| Criterion | Target | Measured | Verdict | Evidence |
|---|---|---|---|---|
| E2E smoke suite | 63/63 checks passed | 63/63 checks passed | PASS | `docs/qa/e2e_smoke.log` |
| `axe-core` WCAG A/AA | 0 critical, 0 serious across 15 pairs | 0 critical, 0 serious (0 total violations across 15 pairs) | PASS | `docs/qa/axe/*.json`, `docs/qa/metrics.json` |
| Horizontal page overflow | 0/15 with `scrollWidth > clientWidth` | 0/15 (`doc` and `body` match viewport on all 15) | PASS | `docs/qa/metrics.json` |
| Console / page app errors | 0 app errors (incl. live SSE stream) | 0 console/page errors on all 15 loads; 0 on live `/upload` SSE | PASS | `docs/qa/metrics.json`, `docs/qa/stream.json` |
| STEP 2a polish items (1-3) | 3/3 pass stated measurements | 3/3 pass (`1` occurrence, `207<=286px`, `0.0px` diff) | PASS | `docs/qa/metrics.json`, `docs/qa/polish_extra.json` |
| STEP 2c design claims | All 13 claims pass | 13/13 pass | PASS | `docs/qa/metrics.json` |
| Accuracy 40-doc (`raw_v4.json`) | Decisions >= 90%, fields >= 95% | Decisions `40/40 (100.0%)`, fields `232/240 (96.7%)` | PASS | `docs/qa/scoreboard_v4_recheck.json` |
| Accuracy generalization (`raw.json`) | Reported honestly (no threshold) | Decisions `20/20 (100.0%)`, fields `108/111 (97.3%)` (first draw `17/20`, `85.0%`) | PASS | `docs/qa/scoreboard_gen_recheck.json` |
| Visual defects | 0 BLOCKER, 0 SERIOUS | 0 BLOCKER, 0 SERIOUS, 4 POLISH | PASS | `docs/qa/screens/*.png` |

### 3.1 STEP 2a Polish Items (`374c80f` Re-Test)

1. **Detail hero `CONTROLLING DECISION` (1440):** Key phrase `"manual verification"` appears `1` time (`"New vendor 'Nova Robotics LLC' requires manual verification before payment"`). Decoded summary and agent reasoning no longer duplicate (`docs/qa/metrics.json`).
2. **`/audit` `#audit-invoice-select` at 390:** Select outer width `324px`, `clientWidth: 322px`, padding `8px` left / `28px` right -> content box `286px`. Selected option `"1A0273B2 · Unread document · $0.00"` (34 chars) measures `207px <= 286px`; all 10 options fit (`<= 247px <= 286px`) (`docs/qa/metrics.json`).
3. **Detail two-column alignment at 1440:** Left column (`top: 689.27, bottom: 1564.42, height: 875.16`) and right column (`top: 689.27, bottom: 1564.42, height: 875.16`) match to `0.00px`; `Source text (OCR)` card (`bottom: 1564.42`) and `Confirmation slip` card (`bottom: 1564.42`) end at the exact same y (`<= 8px`) (`docs/qa/polish_extra.json`).

### 3.2 STEP 2b Live Intake Stream & STEP 2c Design Claims

- **Live intake stream (`docs/qa/stream.json`):** Uploading `sample-new-vendor.pdf` on `/upload` produced `0` console errors (`0` duplicate-key warnings), `0` page errors, and `7` unique `[role="log"] li` rows (`row_count: 7`, `unique_rows: 7`).
- **Design claims (1440 unless noted, `docs/qa/metrics.json`):**
  - Money column: 10/10 cells have `textAlign: "right"`, `fontVariantNumeric: "tabular-nums"`, and identical `right = 475`.
  - Confidence bar: 10/10 tracks share `left = 715` and `width = 40`.
  - Vendor names: 0/10 truncated (`197 <= 197` across all rows).
  - Rule trace: 10/10 cells fit (`162 <= 162`, `textOverflow: "clip"`); `new_vendor_verification` wraps only at `_` (`["new_vendor_", "verification"]`).
  - Disposition badges: 10/10 fit inside cell content box (`badgeLeft >= 819`, `badgeRight <= 914.92 <= 919`).
  - `role="region"` scroll wrappers: All 4 scroll wrappers (`Decision lines`, `Vendor baseline`, `Line items`, `Full audit register`) have `tabindex="0"` and `overflowX/Y: "auto"` (2 non-scroll SVG/ladder landmarks have `overflow: visible` and no `tabindex`).
  - Audit timestamps: `0` `AM/PM` matches across 390/834/1440; 24-hour `HH:MM:SS` (`14:43:36`) verified.
  - Mobile filters (`/` at 390): Visible search input (`272x34px`) and collapsed `<details>` `"Filters"` (`open: false`, `visible: true`).
  - Upload dropzone (`/upload` at 1440): Uses visible text (`ariaLabel: null`, `ariaLabelledBy: null`).
  - Register panel vs aside (`/` at 1440): Identical `top: 351.73`, `bottom: 1056.08`, `height: 704.34`.
  - Approvals cards (`/approvals` at 1440): `hasThresholdFigure: false`, `repeatedSentences: []`.
  - Detail hero seal: `1/21` `svg[role="img"]` (`Decision seal 3PZ57Z`) has `tabindex="0"`, accepts `.focus()`, renders `2px solid rgb(29, 77, 67)` outline; `0/25` row seals on `/` have `tabindex`.
  - Unread fallback copy: `13/13` occurrences across `/` and `/audit` are exact `"Unread document"`.

## 4. Per-Route Findings

- **`/` (Decision register):** `docs/qa/screens/home-390.png`, `docs/qa/screens/home-834.png`, `docs/qa/screens/home-1440.png`
  - 390 renders stacked cards, search input, and collapsed `Filters`; 834 scrolls the register table inside its `overflow-x-auto` wrapper (`doc=834/834`); 1440 aligns register and Confirmation Slip panels (`704.34px`) cleanly.
- **`/upload` (Intake desk):** `docs/qa/screens/upload-390.png`, `docs/qa/screens/upload-834.png`, `docs/qa/screens/upload-1440.png`, `docs/qa/screens/upload-confirmation-1440.png`
  - Dropzone, staged card (`sample-new-vendor.pdf`), batch register, live 7-row pipeline log (`07 events`, `COMPLETE`), and stamped Confirmation Slip (`validation_failed` on duplicate against earlier e2e upload) render cleanly.
- **`/approvals` (Approval desk):** `docs/qa/screens/approvals-390.png`, `docs/qa/screens/approvals-834.png`, `docs/qa/screens/approvals-1440.png`
  - Policy threshold ladder plots `$200.00` in `AUTO (< $500)`. `Nova Robotics LLC` pending card renders without duplicated sentences or invented threshold rows.
- **`/audit` (Transparency report):** `docs/qa/screens/audit-390.png`, `docs/qa/screens/audit-834.png`, `docs/qa/screens/audit-1440.png`
  - KPI strip (`51` decisions, `50%` automation, `98.8%` avg confidence, `0` low confidence), `Rules that fired`, 24-hour audit trail, unclipped mobile `#audit-invoice-select` (`1A0273B2 · Unread document · $0.00`), and scrollable `Vendor baseline` table render cleanly.
- **`/invoices/e29f3565-227e-4b0c-81e4-b4cf2050390e` (Instrument dossier):** `docs/qa/screens/invoice-detail-390.png`, `docs/qa/screens/invoice-detail-834.png`, `docs/qa/screens/invoice-detail-1440.png`
  - Hero card displays one decision sentence under `CONTROLLING DECISION`, focusable Guilloche seal `3PZ57Z`, 5-stage pipeline route, matched two-column bottom alignment at 1440 (`1564.42px`), line items, 5 validation controls, and 9-row audit register.

## 5. Accessibility Detail

- **`axe-core` WCAG 2.0/2.1 A/AA:** **0 violations** (0 critical, 0 serious, 0 moderate, 0 minor) across all 15 route-width combinations (`docs/qa/axe/*.json`).
- **Header nav at 390:** `0` pairwise bounding-box overlaps across all 5 routes (`docs/qa/metrics.json`).
- **Keyboard focus & landmarks:** Only the detail hero seal (`svg[role="img"]`) has `tabindex="0"` and visible `2px solid rgb(29, 77, 67)` focus outline. All 4 `role="region"` scroll wrappers expose `tabindex="0"`. (See Visual/Polish #1 regarding `Resolved decisions` on `/approvals`.)

## 6. Visual Analysis

Across all 16 screenshots, the ledger aesthetic (`#fbfbf6` paper on `#e8efe6` ground, `#1d4d43` structural green, tabular numerals, engraved Guilloche seals) is visually coherent with clear hierarchy and intentional security-print geometry. All 3 polish defects from `d445145` are visually verified closed.

**Defects by severity:**
- **BLOCKER:** 0
- **SERIOUS:** 0
- **POLISH (4 items):**
  1. `docs/qa/screens/approvals-390.png` (`Resolved decisions` table wrapper): `overflow-x: auto` container (`scrollWidth: 680 > clientWidth: 356`) lacks `role="region"` and `tabindex="0"`, preventing keyboard-only horizontal scroll (`docs/qa/polish_extra.json`).
  2. `docs/qa/screens/invoice-detail-1440.png` (`Source text (OCR)` panel): stretching `flex-1` aligns the outer card bottoms cleanly (`0.00px` diff), leaving ~220px of empty `#fbfbf6` background inside the card below short 242-char OCR text.
  3. `docs/qa/screens/home-834.png` (register table container): horizontal scroll edge clips mid-`DISPOSITION` badge with `AGE` off-screen and no subtle scroll cue.
  4. `docs/qa/screens/upload-confirmation-1440.png` (`Live pipeline stream` log rows): all 7 rows display second-granularity timestamps (`14:45:39`), hiding sub-second step timing without opening the Confirmation Slip.

## 7. Accuracy Re-Scores vs `docs/ACCURACY_REPORT.md`

Re-scored with `scripts/accuracy_score.py` (`docs/qa/scoreboard_v4_recheck.json`, `docs/qa/scoreboard_gen_recheck.json`, `docs/qa/scoreboard_gen_first_recheck.json`):

| Corpus / Metric | `docs/ACCURACY_REPORT.md` | Re-scored | Match |
|---|---|---|---|
| 40-doc (`raw_v4.json`) decisions | 40 / 40 = 100 % (20/20 scan, 20/20 text) | 40/40 (100.0%; 20/20 scan, 20/20 text) | Exact |
| 40-doc (`raw_v4.json`) fields | 232 / 240 = 96.7 % (96.8% scan, 96.5% text) | 232/240 (96.7%; 122/126 scan, 110/114 text) | Exact |
| 40-doc line items | 35/35 docs, 45/45 rows | 35/35 docs, 45/45 rows | Exact |
| Generalization (`raw.json`) decisions | 20/20 (100 %) | 20/20 (100.0%; 8/8 scan, 12/12 text) | Exact |
| Generalization (`raw.json`) fields | 108/111 (97.3 %) | 108/111 (97.3%; 48/49 scan, 60/62 text) | Exact |
| Generalization first draw (`raw_v1_firstdraw.json`) | 17/20 (85.0 %), 108/111 (97.3 %) | 17/20 (85.0 %), 108/111 (97.3 %) | Exact |

**Honesty cross-checks:**
1. **Six silent due-date documents (`pdftotext -layout` / `tesseract`):** PASS on all 6 (`invoices/clean_05.pdf`, `invoices/po_mismatch_05.pdf`, `invoices/line_total_tamper_05.pdf`, `invoices/high_value_05.pdf`, `scans/math_error_05.png`, `scans/unknown_vendor_05.png`). Every document ends with `"Computer generated statement. No signature required."` and prints `Dated <date>` with zero due date and zero payment terms.
2. **Tax-arithmetic rule on `generalization/scans/gen_math_04.png`:** PASS. OCR shows `Steel Bracket 10 15.00 150.00` + `Hex Bolts M8 200 1.50 300.00`, `Subtotal $450.00`, `Tax $22.50`, `Total $450.00`. `generalization/raw.json` records `amount_verification` firing `tax_not_applied_to_total` -> `needs_review` / `validation_failed`.
3. **Minor narrative path typos in `docs/ACCURACY_REPORT.md` (non-numeric):** line 331 named `invoices/math_error_04` for absent-tax-as-`0.0`, whereas `raw_v4.json` records `scans/math_error_04.png`; lines 294-295 and 334 described `gen_clean_06` as a scan, whereas `generalization/raw.json` records it as `variant: "text"`. Both were corrected in place during this pass (three prose edits, no number changed, PDF rebuilt); no table or score was affected.

## 8. Reproduce

```bash
mkdir -p /tmp/verify6
cd /home/hermes/invoiceflow-wt-verify6/backend && env -u http_proxy -u https_proxy LLM_STUB=1 \
  DATABASE_URL=sqlite:////tmp/verify6/run.db CORS_ORIGINS="http://localhost:3060,http://127.0.0.1:3060" \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8060 &
cd /home/hermes/invoiceflow-wt-verify6/frontend && rm -rf .next && env -u http_proxy -u https_proxy \
  NEXT_PRIVATE_OUTPUT_TRACE_ROOT=/home/hermes NEXT_PUBLIC_API_URL=http://127.0.0.1:8060 npx next dev -p 3060 &

cd /home/hermes/invoiceflow-wt-verify6
env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8060 | tee docs/qa/e2e_smoke.log
env -u http_proxy -u https_proxy curl -s -X POST http://127.0.0.1:8060/api/seed/
env -u http_proxy -u https_proxy curl -sL http://127.0.0.1:8060/api/invoices/ > docs/qa/invoices.json
env -u http_proxy -u https_proxy /usr/bin/python3 docs/qa/verify_gate.py
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/accuracy/raw_v4.json --json docs/qa/scoreboard_v4_recheck.json
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/generalization/raw.json --json docs/qa/scoreboard_gen_recheck.json
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/generalization/raw_v1_firstdraw.json --json docs/qa/scoreboard_gen_first_recheck.json
```

## 9. Residual Risks & Recommended Next Fixes (Ranked)

1. **Keyboard scrollability on `/approvals` `Resolved decisions` table:** Add `role="region"`, `tabindex="0"`, and `aria-label` to the `overflow-x-auto` table wrapper (`docs/qa/screens/approvals-390.png`, `docs/qa/polish_extra.json`).
2. **`docs/ACCURACY_REPORT.md` prose paths (already fixed here):** the two file-path typos were corrected in place in this pass, so this is only a reminder to keep prose paths in sync with `truth.json` when documents move.
3. **Optional visual polish:** Add a subtle horizontal-scroll fade hint at 834px on `/` (`docs/qa/screens/home-834.png`) and render millisecond deltas in the `/upload` SSE log (`docs/qa/screens/upload-confirmation-1440.png`).
4. **Worktree `turbopack.root` ergonomics:** Running `next dev` from a git worktree with symlinked `node_modules` requires `NEXT_PRIVATE_OUTPUT_TRACE_ROOT`.
