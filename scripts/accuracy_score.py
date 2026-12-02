"""Score a raw.json produced by scripts/accuracy_run.py.

Two independent axes, reported separately because they fail for different reasons:

  decision accuracy  — does the pipeline land on the right status + rule_fired?
                       (extraction quality, rule correctness and routing combined)
  extraction accuracy — are the structured fields exactly right, per field, so a
                       decision can be traced back to what the model actually read.

Usage:
  backend/.venv/bin/python scripts/accuracy_score.py            # newest raw.json
  backend/.venv/bin/python scripts/accuracy_score.py path/to/raw.json --json out.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACC = ROOT / "backend" / "demo-data" / "accuracy"

FIELDS = ["invoice_number", "vendor_name", "amount", "currency", "tax_amount",
          "invoice_date", "due_date", "po_number"]
PUNCT = re.compile(r"[^a-z0-9 ]+")
WS = re.compile(r"\s+")


def norm_text(v) -> str:
    if v is None:
        return ""
    s = str(v).lower()
    s = PUNCT.sub(" ", s)
    return WS.sub(" ", s).strip()


def norm_num(v):
    if v is None or v == "":
        return None
    try:
        return round(float(str(v).replace(",", "").replace("$", "")), 2)
    except (TypeError, ValueError):
        return v


def norm_date(v):
    if not v:
        return None
    s = str(v)[:10]
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            d = datetime.strptime(s, fmt).date()
            return d.isoformat()
        except ValueError:
            continue
    return s


def field_equal(field: str, want, got) -> bool:
    if field in {"amount", "tax_amount"}:
        a, b = norm_num(want), norm_num(got)
        if a is None and b is None:
            return True
        if a is None or b is None:
            return False
        return abs(float(a) - float(b)) <= 0.01
    if field in {"invoice_date", "due_date"}:
        a, b = norm_date(want), norm_date(got)
        if not a and not b:
            return True
        return a == b
    if field == "currency":
        return (norm_text(want) or "usd") == (norm_text(got) or "usd")
    return norm_text(want) == norm_text(got)


def line_equal(want: dict, got: dict) -> bool:
    return (
        norm_text(want.get("description")) == norm_text(got.get("description"))
        and field_equal("amount", want.get("quantity"), got.get("quantity"))
        and field_equal("amount", want.get("unit_price"), got.get("unit_price"))
        and field_equal("amount", want.get("total"), got.get("total"))
    )


def pct(n: int, d: int) -> float:
    return (100.0 * n / d) if d else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", nargs="?", default=None)
    ap.add_argument("--json", default=None, help="write the scoreboard as JSON")
    args = ap.parse_args()

    raw_path = Path(args.raw) if args.raw else ACC / "raw.json"
    if not raw_path.exists():
        print(f"no raw results at {raw_path}; run scripts/accuracy_run.py first")
        return 2
    payload = json.loads(raw_path.read_text())
    records = payload.get("records") or []
    if not records:
        print("raw.json holds no records")
        return 2

    # truth.json next to the raw file wins over the expectation that was live when
    # the record was written: a run must be gradeable against a revised ground
    # truth without re-uploading 40 documents (or, worse, silently grading against
    # the old expectations and reporting a miss that no longer exists).
    truth_path = raw_path.parent / "truth.json"
    truth_expect: dict[str, dict] = {}
    if truth_path.exists():
        try:
            for entry in json.loads(truth_path.read_text()).get("entries", []):
                truth_expect[entry["file"]] = entry.get("expect") or {}
        except Exception as exc:  # never let a malformed truth file break scoring
            print(f"warning: could not read {truth_path}: {exc}")
    if truth_expect:
        for r in records:
            if r.get("file") in truth_expect:
                r["expect"] = truth_expect[r["file"]]

    # ---- decision accuracy ------------------------------------------------
    dec = {"overall": [0, 0], "by_class": {}, "by_variant": {}, "status_only": [0, 0]}
    misses = []
    for r in records:
        exp = r.get("expect") or {}
        want = (exp.get("status"), exp.get("rule_fired"))
        got = (r.get("status"), r.get("rule_fired"))
        hit = want == got
        status_hit = want[0] == got[0]
        dec["overall"][1] += 1
        dec["overall"][0] += 1 if hit else 0
        dec["status_only"][1] += 1
        dec["status_only"][0] += 1 if status_hit else 0
        for key, bucket in (("by_class", r.get("class")), ("by_variant", r.get("variant") or "?")):
            d = dec[key].setdefault(bucket, [0, 0])
            d[1] += 1
            d[0] += 1 if hit else 0
        if not hit:
            misses.append({
                "file": r["file"], "class": r["class"], "variant": r["variant"],
                "want": {"status": want[0], "rule": want[1]},
                "got": {"status": got[0], "rule": got[1]},
                "extracted": r.get("fields"), "error": r.get("error"),
            })

    # ---- extraction accuracy ---------------------------------------------
    # non_invoice documents legitimately have no invoice fields; scoring them as
    # extraction targets would punish correct behaviour, so they are reported apart.
    ext = {f: [0, 0] for f in FIELDS}
    ext_variant: dict[str, dict[str, list[int]]] = {}
    li_stats = {"count": [0, 0], "rows": [0, 0], "documents": [0, 0]}
    field_misses = []
    for r in records:
        if r.get("class") == "non_invoice":
            continue
        truth = r.get("truth_fields") or {}
        got = r.get("fields") or {}
        variant = r.get("variant") or "?"
        vbucket = ext_variant.setdefault(variant, {f: [0, 0] for f in FIELDS})
        for f in FIELDS:
            want, have = truth.get(f), got.get(f)
            if want in (None, "") and have in (None, ""):
                continue  # nothing to extract, nothing extracted
            good = field_equal(f, want, have)
            ext[f][1] += 1
            ext[f][0] += 1 if good else 0
            vbucket[f][1] += 1
            vbucket[f][0] += 1 if good else 0
            if not good:
                field_misses.append({"file": r["file"], "field": f, "want": want, "got": have})

        tli = r.get("truth_line_items") or []
        gli = r.get("line_items") or []
        if tli:
            li_stats["documents"][1] += 1
            count_ok = len(tli) == len(gli)
            li_stats["count"][1] += 1
            li_stats["count"][0] += 1 if count_ok else 0
            li_stats["documents"][0] += 1 if count_ok and all(
                line_equal(a, b) for a, b in zip(tli, gli)) else 0
            for a, b in zip(tli, gli):
                li_stats["rows"][1] += 1
                li_stats["rows"][0] += 1 if line_equal(a, b) else 0

    # ---- report -----------------------------------------------------------
    d_ok, d_all = dec["overall"]
    s_ok, s_all = dec["status_only"]
    print(f"raw: {raw_path}  ({len(records)} records, model={payload.get('meta', {}).get('model')})")
    print()
    print("DECISION ACCURACY (status + rule_fired must both match)")
    print(f"  overall            {d_ok}/{d_all}  {pct(d_ok, d_all):.1f}%")
    print(f"  status only        {s_ok}/{s_all}  {pct(s_ok, s_all):.1f}%")
    for bucket, (a, b) in sorted(dec["by_class"].items()):
        print(f"  {bucket:<18} {a}/{b}  {pct(a, b):.1f}%")
    print("  by input type:")
    for bucket, (a, b) in sorted(dec["by_variant"].items()):
        print(f"    {bucket:<9}       {a}/{b}  {pct(a, b):.1f}%")

    print()
    print("EXTRACTION ACCURACY (exact match after normalisation; non_invoice excluded)")
    for f in FIELDS:
        a, b = ext[f]
        print(f"  {f:<16} {a}/{b}  {pct(a, b):.1f}%")
    total_ok = sum(v[0] for v in ext.values())
    total_all = sum(v[1] for v in ext.values())
    print(f"  {'ALL FIELDS':<16} {total_ok}/{total_all}  {pct(total_ok, total_all):.1f}%")
    for variant, fields in sorted(ext_variant.items()):
        a = sum(v[0] for v in fields.values())
        b = sum(v[1] for v in fields.values())
        print(f"    {variant:<9}       {a}/{b}  {pct(a, b):.1f}%")
    print(f"  line items: docs fully correct {li_stats['documents'][0]}/{li_stats['documents'][1]}"
          f"  row matches {li_stats['rows'][0]}/{li_stats['rows'][1]}")

    print()
    print("GATE")
    gates = {
        "decision >= 90%": pct(d_ok, d_all) >= 90.0,
        "field exact-match >= 95%": pct(total_ok, total_all) >= 95.0,
        "no error status": not any(r.get("status") == "error" for r in records),
        "all uploads accepted": all(r.get("upload_http") in (200, 201, 202) for r in records),
    }
    for name, ok in gates.items():
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")

    if misses:
        print()
        print("DECISION MISSES")
        for m in misses:
            print(f"  {m['file']:<34} want {m['want']['status']}/{m['want']['rule']}"
                  f"  got {m['got']['status']}/{m['got']['rule']}")
    if field_misses:
        print()
        print(f"FIELD MISSES ({len(field_misses)})")
        for m in field_misses[:25]:
            print(f"  {m['file']:<34} {m['field']:<14} want={m['want']!r} got={m['got']!r}")
        if len(field_misses) > 25:
            print(f"  ... {len(field_misses) - 25} more")

    board = {
        "raw": str(raw_path),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "meta": payload.get("meta", {}),
        "records": len(records),
        "decision": {
            "overall_pct": round(pct(d_ok, d_all), 2), "overall": f"{d_ok}/{d_all}",
            "status_only_pct": round(pct(s_ok, s_all), 2),
            "by_class": {k: f"{v[0]}/{v[1]}" for k, v in dec["by_class"].items()},
            "by_variant": {k: f"{v[0]}/{v[1]}" for k, v in dec["by_variant"].items()},
        },
        "extraction": {
            "all_fields_pct": round(pct(total_ok, total_all), 2),
            "all_fields": f"{total_ok}/{total_all}",
            "by_field": {f: f"{v[0]}/{v[1]}" for f, v in ext.items()},
            "by_variant": {k: f"{sum(x[0] for x in v.values())}/{sum(x[1] for x in v.values())}"
                           for k, v in ext_variant.items()},
            "line_item_docs": f"{li_stats['documents'][0]}/{li_stats['documents'][1]}",
            "line_item_rows": f"{li_stats['rows'][0]}/{li_stats['rows'][1]}",
        },
        "gates": gates,
        "decision_misses": misses,
        "field_misses": field_misses,
    }
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(board, indent=1))
        print(f"\nscoreboard -> {args.json}")
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
