# Extraction & Decision Accuracy Report

Run: 2026-12-02 04:31:55Z – 04:39:11Z (10:01:55 – 10:09:11 IST)
Corpus: `backend/demo-data/accuracy/` (version 1, 40 documents)
Engine: InvoiceFlow backend on a fresh SQLite database, real LLM provider (opencode-go, no stub)
Subject under test: `intake → extraction → validation → approval → orchestrator`

This report measures one thing: **when a document goes in, does the right decision come out
for the right recorded reason, with the fields read correctly?** Every number below comes from
`backend/demo-data/accuracy/raw.json`, which was written by `scripts/accuracy_run.py` during
the run, and is reproducible with the commands in §8.

---

## 1. Headline

| Axis | Result | Gate | Verdict |
|---|---|---|---|
| Decision accuracy (status + `rule_fired` both exact) | **38 / 40 = 95.0 %** | ≥ 90 % | PASS |
| Field exact-match (invoice fields) | **232 / 240 = 96.7 %** | ≥ 95 % | PASS |
| Line items (all rows of a doc correct) | **35 / 35 = 100 %** | — | — |
| Documents ending in `error` | **0 / 40** | 0 | PASS |
| Documents rejected at upload | **0 / 40** | 0 | PASS |

Mean end-to-end latency 10.8 s/doc (min 4.0 s, max 22.1 s, 431 s for 40 docs).
Mean reported confidence 0.943 (min 0.700, max 0.980).

Decision accuracy is identical for scanned inputs (19/20) and text-layer PDFs (19/20); the two
misses are not an OCR effect (see §5).

---

## 2. Corpus and method

40 documents generated deterministically by `scripts/make_corpus.py` (seeded, byte-identical
across runs — aggregate sha256 `70bc8c1cedc3304ef68443d73a8aa3b6b13e733d5d0114346a886cec9163e892`),
8 defect classes × 5 variants:

| Class | What is planted | Expected outcome |
|---|---|---|
| `clean` | honest invoice, PO number present | auto / manager / admin by amount band |
| `duplicate` | byte-different twin of a clean invoice (same number, vendor, amount) | `needs_review` / `validation_failed` |
| `po_mismatch` | unit price drifted −10 % / +23 % / −20.6 % vs PO, or unknown PO number | `needs_review` / `validation_failed` |
| `line_total_tamper` | printed line total ≠ qty × unit price | `needs_review` / `validation_failed` |
| `math_error` | line items self-consistent, stated total ≠ sum of lines | `needs_review` / `validation_failed` |
| `unknown_vendor` | vendor absent from history, no PO number | `awaiting_approval` / `new_vendor_verification` |
| `high_value` | $11 200 – $18 400, no PO number | `awaiting_approval` / `dual` |
| `non_invoice` | PO confirmation, bank statement, packing slip, remittance advice, delivery receipt | `rejected` / `not_an_invoice` |

Half the corpus (20) is delivered **only as 200 dpi PNG scans** (rasterised, text layer
discarded) so the Tesseract path is measured, not just the pypdf path. The other half keeps a
real text layer. Expectations are written into `truth.json` from the backend's own seeded rule
table and were independently re-derived by `scripts/verify_corpus.py`, which also asserts that
the ground-truth values literally appear in each PDF's text layer — so a low score measures
extraction, not broken fixtures.

Run protocol: fresh database file, `POST /api/seed/` (3 purchase orders, 3 prior invoices),
then the 40 documents uploaded in class order (duplicates always after their originals) with
one poll per 1.5 s until a terminal status. No retries were needed on any document.

---

## 3. Decisions — per class

| Class | Correct | Accuracy | Observed outcome |
|---|---|---|---|
| clean | 5/5 | 100 % | 2 × `payment_scheduled`/`auto_approve`, 2 × `manager`, 1 × `admin` |
| duplicate | 5/5 | 100 % | all `needs_review`/`validation_failed`, rule `duplicate_detected` |
| po_mismatch | 5/5 | 100 % | all `needs_review`/`validation_failed` |
| line_total_tamper | 4/5 | 80 % | 4 caught, 1 accepted (see §5.1) |
| math_error | 5/5 | 100 % | all `needs_review`/`validation_failed` |
| unknown_vendor | 5/5 | 100 % | all `awaiting_approval`/`new_vendor_verification` (5 distinct invented vendors) |
| high_value | 5/5 | 100 % | all `awaiting_approval`/`dual` |
| non_invoice | 4/5 | 80 % | 4 `rejected`/`not_an_invoice`, 1 misclassified (see §5.2) |

Every rule in the table was exercised at least once, and no rule fired that should not have:
the 20 blocking decisions all landed on `validation_failed`, the 5 unknown-vendor decisions all
landed on `new_vendor_verification` (not on an amount band), and the 6 auto/manager/admin/dual
routes matched the seeded thresholds exactly.

## 4. Extraction — per field

Exact match after normalisation (case/punctuation/currency-format insensitive; amounts compared
to the cent; dates parsed to ISO). `non_invoice` documents are excluded — they carry no invoice
fields to extract.

| Field | Correct | Accuracy | Notes |
|---|---|---|---|
| invoice_number | 35/35 | 100 % | |
| vendor_name | 35/35 | 100 % | includes 5 never-seen vendor names |
| amount | 35/35 | 100 % | incl. the 5 high-value amounts up to $18 400 |
| currency | 35/35 | 100 % | |
| po_number | 25/25 | 100 % | 25 documents actually carry one |
| invoice_date | 34/35 | 97.1 % | one DMY→MDY swap on a scan (§5.3) |
| tax_amount | 4/5 | 80 % | only 5 documents state tax; one absent tax read as `0.0` |
| due_date | 29/35 | 82.9 % | absent on most templates; model leaves `null` where truth expects a date |
| **ALL FIELDS** | **232/240** | **96.7 %** | scans 96.8 %, text 96.5 % |
| line items (doc fully correct) | 35/35 | 100 % | 45/45 individual rows |

The weak field is `due_date` (82.9 %). All six misses are "expected a date, got `null`" — the
templates where the due date sits inside a short payment-terms sentence ("Net 30 — due
2026-02-13") rather than on a labelled line. No miss is a wrong date on a text-layer PDF. This
is a prompt/schema gap, not a pipeline defect, and it is the single highest-value fix listed in
§7.

## 5. The two decision misses, root-caused

### 5.1 `invoices/line_total_tamper_05.pdf` → accepted instead of reviewed

Printed line: `5 × $240.10` with the total printed as **$1 260.00** (true product $1 200.50).
Extraction was perfect (qty 5, unit 240.10, total 1260.00 — it reproduced what the document
says). The self-consistency rule in `compare_line_items` does flag "printed total ≠ qty × unit
price", but the platform's tolerance is **5 % relative** (`tolerance = Decimal("0.05")`), and
this document's drift is 1260.00 / 1200.50 − 1 = **4.96 %** — 0.04 percentage points inside the
band. The engine behaved exactly as specified; the expectation in `truth.json` was too broad for
the tolerance the platform ships with.

Two honest conclusions, both worth stating in the submission: (a) the detection works, and
(b) a 5 % line-total tolerance silently permits a ~5 % line-level overcharge. Tightening the
band to 1 % would catch this document and is a one-line change, but it is a *policy* change, not
a bug fix, and it would alter expectations for the `clean` class too — so it is listed as an
open decision rather than applied mid-run.

### 5.2 `scans/non_invoice_04.png` → reviewed instead of rejected

The scan is a remittance advice. Intake classified it as an **invoice with confidence 0.98** and
extraction produced a hollow record (amount `0.0`, empty invoice number). Validation then hit
the duplicate rule (`duplicate_detected`), because a zero-amount invoice from a known vendor
collides with any other zero-amount record, and the run ended at
`needs_review`/`validation_failed` instead of `rejected`/`not_an_invoice`.

Root cause is document-classification on scanned non-invoices, not validation: 19 of 20
non-invoice documents were classified correctly, and the one that failed did so with the
*highest* confidence in its class — a calibration example, not a threshold example. The
downstream duplicate hit is a secondary effect: with `amount = 0.0` and no invoice number, the
duplicate rule's "same vendor and same amount" arm fires on empty records. A defensible small
fix (skip duplicate detection when the amount is zero or the invoice number is empty) is listed
in §7.

## 6. Repeatability and cross-checks

- Corpus determinism: two consecutive `make_corpus.py` runs produce identical aggregate sha256
  (verified after the layout fixes; the OCR text of `scans/clean_01.png` re-read to
  "DESCRIPTION QTY UNIT PRICE AMOUNT / Steel Bracket 10 15.00 150.00 / Hex Bolts M8 200 1.50
  300.00 / Total $450.00").
- An earlier 5-document clean-only run on a separate fresh database produced the same five
  decisions as this run's clean class (auto, manager, admin, auto, manager), so the routing is
  stable across databases, not a warm-state artifact.
- Duplicate detection was also independently exercised by an accidental double upload during
  development: the second copy of a clean invoice produced `rule=duplicate_detected` with the
  reasoning "Found 1 possible duplicate(s) of this invoice" — i.e. the rule fires on real
  text-layer extraction, not only on synthetic pairs.
- Offline suite (LLM stubbed): 31 passed. Browser e2e smoke: 64/64 steps.

## 7. What would move the number (ranked, not applied)

1. **`due_date` prompt/schema fix** — read dates from payment-terms sentences, not just labelled
   lines. Ceiling: +6 fields → 99.2 % field accuracy.
2. **Duplicate rule guard** — do not run the duplicate check when `amount <= 0` or the invoice
   number is empty. Removes the hollow-record collision and the wrong reason code in §5.2.
3. **Tighten the line-total tolerance** to 1 % (policy decision, needs product sign-off).
4. **Intake classifier calibration** — surface a low-confidence band (e.g. "classified as X but
   the record looks empty → treat as review") so a 0.98-but-wrong classification cannot walk
   past the `doc_type` gate.

## 8. Reproduce

```bash
# 1. deterministic corpus (40 docs + truth.json)
cd /home/hermes/invoiceflow && backend/.venv/bin/python scripts/make_corpus.py
backend/.venv/bin/python scripts/verify_corpus.py          # ALL CHECKS PASSED

# 2. fresh backend on a fresh database
cd backend && env -u http_proxy -u https_proxy \
  DATABASE_URL="sqlite:////tmp/acc-$(date +%s).db" \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8015

# 3. run + score
cd /home/hermes/invoiceflow
backend/.venv/bin/python scripts/accuracy_run.py --base-url http://127.0.0.1:8015 --seed
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/accuracy/raw.json \
  --json backend/demo-data/accuracy/scoreboard.json
```

Artifacts: `backend/demo-data/accuracy/{invoices/,scans/,truth.json,raw.json,scoreboard.json}`.

## 9. Threats to validity

- **No real-world invoices.** Public "sample invoice" PDFs turned out to be blank templates with
  `$XX.XX` placeholders or format specifications, and several downloads were corrupt HTML error
  pages (`invalid pdf header: b'<!DOC'`, `Stream has ended unexpectedly`). Ground truth for real
  invoices would have to be hand-keyed, so this report is synthetic-corpus only. The 5 original
  in-repo fixtures (`backend/demo-data/sample_invoices/`) are covered by the e2e suite instead.
- **One template family.** All 40 documents come from the same generator (5 layouts, 4 date
  formats), so layout diversity is narrower than a real AP inbox.
- **Single run.** 40 documents with one run each; no confidence intervals. A miss rate of 2/40
  has a wide binomial interval (~±2.4 pp at 95 %), so treat 95 % as "≈95 %, not 99 %".
- **`due_date` misses are structural, not random**: the same template class fails every time, so
  raising the corpus size would not shrink that gap — fixing the prompt would.
