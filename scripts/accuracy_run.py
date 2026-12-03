"""Drive the accuracy corpus through a running InvoiceFlow backend.

Uploads every entry of backend/demo-data/accuracy/truth.json in the corpus's
declared class order (so duplicate checks see their originals first), waits for
each invoice to reach a terminal status, and appends the raw API responses to a
JSON file. Scoring is a separate step (scripts/accuracy_score.py) so a run is
never lost to a scorer bug.

Usage:
  # fresh DB, full corpus, real LLM
  cd backend && DATABASE_URL="sqlite:////tmp/acc.db" .venv/bin/python -m uvicorn \
      app.main:app --host 127.0.0.1 --port 8012
  backend/.venv/bin/python scripts/accuracy_run.py --base-url http://127.0.0.1:8012 --seed

  # subsets / partial reruns
  ... --class clean --variant scan
  ... --limit 5 --resume        # skip entries already recorded as terminal

Notes:
  * The backend needs a fresh database: the driver refuses to run against a DB
    that already holds invoices unless --resume is given.
  * The seed endpoint installs the 3 demo POs / 3 prior invoices the corpus was
    built against; without it po_match cannot succeed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
ACC = ROOT / "backend" / "demo-data" / "accuracy"
TRUTH = ACC / "truth.json"

# Statuses after which the pipeline will not change state on its own.
TERMINAL = {
    "needs_review",
    "awaiting_approval",
    "approved",
    "payment_scheduled",
    "paid",
    "rejected",
    "error",
}
POLL_INTERVAL = 1.5
RETRY_STATUS = {429, 500, 502, 503, 504}


def log(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {msg}", flush=True)


def get(client: httpx.Client, path: str, **kw) -> httpx.Response:
    r = client.get(path, **kw)
    for attempt in range(4):
        if r.status_code not in RETRY_STATUS:
            return r
        time.sleep(1.5 * (attempt + 1))
        r = client.get(path, **kw)
    return r


def ordered_entries(data: dict) -> list[dict]:
    """Entries grouped by the corpus upload order, stable inside each class."""
    order = data.get("upload_order") or []
    rank = {c: i for i, c in enumerate(order)}
    entries = list(data["entries"])
    indexed = list(enumerate(entries))
    indexed.sort(key=lambda p: (rank.get(p[1].get("class"), 99), p[0]))
    return [e for _, e in indexed]


def invoice_snapshot(client: httpx.Client, base: str, invoice_id: str) -> dict:
    r = get(client, f"{base}/api/invoices/{invoice_id}")
    if r.status_code != 200:
        return {"_error": f"GET detail {r.status_code}: {r.text[:200]}"}
    return r.json()


def last_rule_fired(detail: dict) -> str | None:
    rule = None
    for entry in detail.get("audit_entries") or []:
        if entry.get("rule_fired"):
            rule = entry["rule_fired"]
    return rule


def wait_terminal(
    client: httpx.Client, base: str, invoice_id: str, timeout: float
) -> tuple[dict, float]:
    start = time.monotonic()
    detail: dict = {}
    while time.monotonic() - start < timeout:
        detail = invoice_snapshot(client, base, invoice_id)
        status = detail.get("status")
        if status in TERMINAL:
            # one confirm read so we never score a transient "approved"
            time.sleep(1.0)
            again = invoice_snapshot(client, base, invoice_id)
            if again.get("status") == status:
                detail = again
            return detail, time.monotonic() - start
        time.sleep(POLL_INTERVAL)
    detail = detail or invoice_snapshot(client, base, invoice_id)
    return detail, time.monotonic() - start


def upload(client: httpx.Client, base: str, path: Path) -> tuple[int, dict | str]:
    r: httpx.Response | None = None
    for attempt in range(4):
        with path.open("rb") as fh:
            r = client.post(
                f"{base}/api/invoices/upload",
                files={"file": (path.name, fh, "application/octet-stream")},
            )
        if r.status_code in RETRY_STATUS:
            time.sleep(2 * (attempt + 1))
            continue
        try:
            return r.status_code, r.json()
        except Exception:  # noqa: BLE001
            return r.status_code, r.text[:300]
    if r is None:
        return 0, "upload never attempted"
    return r.status_code, r.text[:300]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8012")
    ap.add_argument("--corpus", default=str(ACC))
    ap.add_argument("--out", default=str(ACC / "raw.json"))
    ap.add_argument("--class", dest="classes", action="append", default=[])
    ap.add_argument("--variant", dest="variants", action="append", default=[])
    ap.add_argument("--limit", type=int, default=0, help="max entries this run (0 = all)")
    ap.add_argument("--timeout", type=float, default=240.0, help="per-invoice seconds")
    ap.add_argument("--resume", action="store_true", help="skip already-recorded entries")
    ap.add_argument("--seed", action="store_true", help="POST /api/seed/ before uploading")
    ap.add_argument(
        "--email",
        default=os.environ.get("INVOICEFLOW_EMAIL", "daniel.okeefe@invoiceflow.demo"),
        help="account to sign in with (admin: seed + upload authority)",
    )
    ap.add_argument(
        "--password",
        default=os.environ.get("INVOICEFLOW_DEMO_PASSWORD", "invoiceflow-demo-2026"),
        help="password for --email (default: the seeded demo password)",
    )
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    corpus = Path(args.corpus)
    data = json.loads((corpus / "truth.json").read_text())
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    client = httpx.Client(timeout=120.0)

    health = get(client, f"{base}/api/health")
    if health.status_code != 200:
        log(f"backend not healthy at {base}: {health.status_code} {health.text[:200]}")
        return 2

    # The API is closed now: sign in once and carry the bearer token on every call.
    sign_in = client.post(
        f"{base}/api/auth/login",
        json={"email": args.email, "password": args.password},
    )
    if sign_in.status_code != 200 or not sign_in.json().get("token"):
        log(f"sign-in failed for {args.email}: {sign_in.status_code} {sign_in.text[:200]}")
        return 2
    token = sign_in.json()["token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    log(
        "signed in as "
        f"{(sign_in.json().get('user') or {}).get('name', args.email)} "
        f"({(sign_in.json().get('user') or {}).get('role', '?')})"
    )

    existing = {"records": [], "meta": {}}
    if out_path.exists():
        existing = json.loads(out_path.read_text())
    records: list[dict] = existing.get("records", [])
    done = {r["file"] for r in records if r.get("status") in TERMINAL} if args.resume else set()

    if args.resume:
        log(f"resume: {len(done)} entries already terminal")
    else:
        dash = get(client, f"{base}/api/dashboard")
        n = dash.json().get("total_invoices") if dash.status_code == 200 else None
        if n:
            log(
                f"refusing to run: the backend already holds {n} invoices. "
                "Start a fresh DATABASE_URL or pass --resume."
            )
            return 2
        records = []

    if args.seed:
        r = client.post(f"{base}/api/seed/")
        log(f"seed: {r.status_code} {r.text[:120]}")

    entries = ordered_entries(data)
    if args.classes:
        entries = [e for e in entries if e["class"] in set(args.classes)]
    if args.variants:
        entries = [e for e in entries if e.get("variant") in set(args.variants)]
    total = len(entries)
    if args.limit:
        entries = entries[: args.limit]

    meta = {
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base,
        "corpus": data.get("corpus"),
        "corpus_version": data.get("version"),
        "database": data.get("database"),
        "model": os.environ.get("LLM_MODEL") or "backend default",
        "llm_stub": os.environ.get("LLM_STUB"),
        "planned": total,
    }

    ok = 0
    failed = 0
    for i, e in enumerate(entries, start=1):
        rel = e["file"]
        if rel in done:
            log(f"[{i}/{len(entries)}] {rel} — skipped (resume)")
            continue
        path = corpus / rel
        if not path.exists():
            log(f"[{i}/{len(entries)}] {rel} — MISSING FILE on disk")
            failed += 1
            continue

        t0 = time.monotonic()
        code, body = upload(client, base, path)
        rec: dict = {
            "file": rel,
            "class": e["class"],
            "variant": e.get("variant"),
            "template": e.get("template"),
            "pair_with": e.get("pair_with"),
            "expect": e.get("expect"),
            "truth_fields": e.get("fields"),
            "truth_line_items": e.get("line_items"),
            "upload_http": code,
            "invoice_id": None,
            "status": None,
            "rule_fired": None,
            "confidence_score": None,
            "fields": None,
            "line_items": None,
            "audit": None,
            "elapsed_s": None,
            "error": None,
        }
        if code not in (200, 201, 202) or not isinstance(body, dict):
            rec["error"] = f"upload failed {code}: {body if isinstance(body, str) else body}"
            rec["elapsed_s"] = round(time.monotonic() - t0, 2)
            failed += 1
            log(f"[{i}/{len(entries)}] {rel} — UPLOAD FAILED {code}")
        elif not body.get("invoice_id"):
            rec["error"] = f"upload returned no invoice_id: {body}"
            rec["elapsed_s"] = round(time.monotonic() - t0, 2)
            failed += 1
            log(f"[{i}/{len(entries)}] {rel} — UPLOAD RETURNED NO ID")
        else:
            rec["invoice_id"] = body.get("invoice_id")
            detail, elapsed = wait_terminal(client, base, str(rec["invoice_id"]), args.timeout)
            rec["elapsed_s"] = round(elapsed, 2)
            rec["status"] = detail.get("status")
            rec["rule_fired"] = last_rule_fired(detail)
            rec["confidence_score"] = detail.get("confidence_score")
            rec["fields"] = {
                k: detail.get(k)
                for k in (
                    "invoice_number",
                    "vendor_name",
                    "vendor_email",
                    "amount",
                    "currency",
                    "tax_amount",
                    "invoice_date",
                    "due_date",
                    "po_number",
                )
            }
            rec["line_items"] = [
                {
                    "description": li.get("description"),
                    "quantity": li.get("quantity"),
                    "unit_price": li.get("unit_price"),
                    "total": li.get("total"),
                }
                for li in (detail.get("line_items") or [])
            ]
            rec["audit"] = [
                {
                    "agent_name": a.get("agent_name"),
                    "action": a.get("action"),
                    "rule_fired": a.get("rule_fired"),
                    "confidence": a.get("confidence"),
                    "duration_ms": a.get("duration_ms"),
                    "reasoning": (a.get("reasoning") or "")[:400],
                    "created_at": a.get("created_at"),
                }
                for a in (detail.get("audit_entries") or [])
            ]
            if detail.get("_error"):
                rec["error"] = detail["_error"]
            hit = (
                rec["status"] == (e.get("expect") or {}).get("status")
                and rec["rule_fired"] == (e.get("expect") or {}).get("rule_fired")
            )
            ok += 1 if hit else 0
            failed += 0 if hit else 1
            mark = "ok " if hit else "MISS"
            log(
                f"[{i}/{len(entries)}] {rel} — {mark} status={rec['status']} "
                f"rule={rec['rule_fired']} want={e['expect']['status']}/"
                f"{e['expect']['rule_fired']} {rec['elapsed_s']}s"
            )
        records = [r for r in records if r.get("file") != rel] + [rec]
        payload = {"meta": meta, "records": records}
        tmp = out_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=1, default=str))
        tmp.replace(out_path)

    payload = {"meta": {**meta, "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
               "records": records}
    out_path.write_text(json.dumps(payload, indent=1, default=str))
    log(f"wrote {len(records)} records -> {out_path}  (decision matches this run: {ok}, misses: {failed})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
