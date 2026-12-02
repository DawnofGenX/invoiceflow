# InvoiceFlow Independent Ship Verification

- **Verdict:** PASS
- **Commit verified:** `0c9c019` (`main`, worktree `/home/hermes/invoiceflow-wt-ship`, branch `qa/ship`)
- **Live target:** `https://hermes-vm.tailfd1655.ts.net`
- **Date:** 2026-12-02

## Verification Gates

| Gate | Measured Value | Status |
| --- | --- | --- |
| Offline pytest suite (`LLM_STUB=1`) | `62 passed` in 6.35s | PASS |
| Fresh-DB E2E smoke (`:8071`, `LLM_STUB=1`) | `63/63 checks passed` | PASS |
| 40-doc corpus re-score (`raw_v4.json`) | `40/40` decisions (100.0%), `232/240` fields (96.7%), 0 error status | PASS |
| 20-doc generalization re-score (`raw.json`) | `20/20` decisions (100.0%), `108/111` fields (97.3%), 0 error status | PASS |
| Live axe-core (15 route-width pairs) | `0` critical/serious violations | PASS |
| Live horizontal overflow (15 pairs) | `0` pages with `scrollWidth > clientWidth` | PASS |
| Live console/page errors (15 pairs) | `0` app console or uncaught page errors | PASS |
| Live `--paper` CSS token (15 pairs) | `#fbfbf6` on all 15 pairs | PASS |
| Live copy: `/upload` six controls | Contains `"six deterministic controls"`, lacks `"five deterministic"` | PASS |
| Live copy: detail 6 control rows | All 6 labels present on `/invoices/53333790-a9d2-406f-bd49-676703fd031e` | PASS |
| Live copy: record decision trace | Decision sentence, `98.0%` confidence, rule token `admin` (plus trace tokens on `/audit`) | PASS |

## Exact Commands Run

```bash
cd /home/hermes && git -C invoiceflow worktree add -f -b qa/ship /home/hermes/invoiceflow-wt-ship main
ln -s /home/hermes/invoiceflow/backend/.venv /home/hermes/invoiceflow-wt-ship/backend/.venv
ln -s /home/hermes/invoiceflow/frontend/node_modules /home/hermes/invoiceflow-wt-ship/frontend/node_modules
mkdir -p /home/hermes/invoiceflow-wt-ship/docs/qa/ship/{shots,axe}

cd /home/hermes/invoiceflow-wt-ship/backend && LLM_STUB=1 .venv/bin/python -m pytest -q

DATABASE_URL=sqlite:////tmp/ship_verify.db LLM_STUB=1 .venv/bin/python -m uvicorn app.main:app --port 8071 > /tmp/ship_backend.log 2>&1 &
cd /home/hermes/invoiceflow-wt-ship && env -u http_proxy -u https_proxy backend/.venv/bin/python scripts/e2e_smoke.py --base-url http://127.0.0.1:8071

cd /home/hermes/invoiceflow-wt-ship
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/accuracy/raw_v4.json --json docs/qa/ship/scoreboard_40.json
backend/.venv/bin/python scripts/accuracy_score.py backend/demo-data/generalization/raw.json --json docs/qa/ship/scoreboard_20.json

env -u http_proxy -u https_proxy /usr/bin/python3 /home/hermes/.gemini/antigravity-cli/brain/eef6084e-8818-4925-8ca7-586d4e338576/scratch/verify_live.py
```

## Evidence Files

- `docs/qa/ship/e2e_smoke.log` — full E2E smoke output (`63/63 checks passed`)
- `docs/qa/ship/scoreboard_40.json` — 40-doc corpus scoreboard (`40/40` decisions, `232/240` fields)
- `docs/qa/ship/scoreboard_20.json` — 20-doc generalization scoreboard (`20/20` decisions, `108/111` fields)
- `docs/qa/ship/live_verify_summary.json` — aggregated Playwright, `--paper`, and copy check output
- `docs/qa/ship/shots/*.png` — 15 screenshots across `/`, `/upload`, `/approvals`, `/audit`, `/invoices/53333790-a9d2-406f-bd49-676703fd031e` at `390`, `834`, `1440`
- `docs/qa/ship/axe/*.json` — 15 axe-core JSON reports for the same 15 pairs

## What I Could Not Verify

- **Live LLM re-extraction of the 60 corpus documents:** Step 3 re-scored the committed `raw_v4.json` and `raw.json` captures (recorded earlier on `31a777b`), and Steps 1–2 used `LLM_STUB=1`; fresh live LLM calls on all 60 documents were not re-executed.
- **Exact running commit behind the public reverse proxy:** `https://hermes-vm.tailfd1655.ts.net` served current UI copy (`six deterministic controls` and 6 control rows), but no commit-SHA health field was checked to prove the remote process binary/build hash matches `0c9c019` beyond those UI checks.
- **Other invoice statuses on detail view:** Browser checks inspected the first live invoice (`53333790-a9d2-406f-bd49-676703fd031e`, `awaiting_approval` / rule `admin`), not separate detail pages for `auto_approve`, `duplicate_detected`, or `new_vendor`.
- **Known corpus field misses remain present:** 8 misses in 40-doc (6 absent `due_date`, 1 `tax_amount` `None->0.0`, 1 `invoice_date` swap) and 3 misses in 20-doc (2 `tax_amount` `None->0.0`, 1 `invoice_date` swap).
