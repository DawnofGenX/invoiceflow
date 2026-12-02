"""Independent verification of the generalization corpus (truth.json + documents).

Same idea as ``verify_corpus.py`` but for the 20-document generalization set:
it re-derives the facts from the rendered documents instead of trusting the
generator, and refuses a truth file whose fields, arithmetic or class
expectations disagree with what is printed on the page.

It does not need a running backend: everything checked here is intrinsic to the
documents. Behavioural scoring is ``accuracy_run.py`` + ``accuracy_score.py``.

Run:  backend/.venv/bin/python scripts/verify_generalization.py
Exit: 0 all checks pass, 1 anything failed (each failure printed).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "backend" / "demo-data" / "generalization"
TRUTH = GEN / "truth.json"

CLASSES = {
    "clean": 6,
    "duplicate": 2,
    "high_value": 2,
    "math_error": 4,
    "unknown_vendor": 2,
    "non_invoice": 4,
}

AUTO_CEILING = 500.00
MANAGER_CEILING = 5000.00
ADMIN_CEILING = 10000.00
PO_TOLERANCE = 0.05
# Mirrors backend/app/api/seed.py: a "clean" document must agree with the PO
# line by line, not only in total. Checking only the total let two documents
# labelled clean (9 of 10 brackets, 190 of 200 bolts) pass this verifier and then
# be held by the engine -- the corpus was wrong, not the engine.
SEED_POS = {
    "PO-1042": {
        "vendor": "Acme Industrial Supply",
        "total": 450.00,
        "lines": [
            {"description": "Steel Bracket", "quantity": 10, "unit_price": 15.00},
            {"description": "Hex Bolts M8", "quantity": 200, "unit_price": 1.50},
        ],
    },
    "PO-2210": {
        "vendor": "Baker Manufacturing",
        "total": 1200.50,
        "lines": [
            {"description": "Aluminum Sheet 4x8", "quantity": 5, "unit_price": 240.10},
        ],
    },
    "PO-3301": {
        "vendor": "Cobalt Logistics",
        "total": 8750.00,
        "lines": [
            {"description": "Freight - LTL shipment", "quantity": 1, "unit_price": 8750.00},
        ],
    },
}
SEED_VENDORS = {v["vendor"] for v in SEED_POS.values()}

failures: list[str] = []
passes = 0


def fail(msg: str) -> None:
    failures.append(msg)


def ok() -> None:
    global passes
    passes += 1


def text_of(path: Path, variant: str) -> str:
    """Text layer of the document. Scans are OCR'd so the check sees the pixels."""
    if variant == "scan":
        import subprocess
        import tempfile

        with Image.open(path) as im:
            w, h = im.size
            if min(w, h) < 1000:
                fail(f"{path.name}: scan is only {w}x{h} — too low to be realistic")
            im.verify()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "t"
            subprocess.run(["tesseract", str(path), str(out), "--psm", "6"],
                           check=True, capture_output=True)
            return out.with_suffix(".txt").read_text(errors="replace")
    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def money(x) -> float | None:
    return None if x is None else round(float(x), 2)


def expected_band(amount: float) -> tuple[str, str]:
    if amount < AUTO_CEILING:
        return "auto_approve", "payment_scheduled"
    if amount < MANAGER_CEILING:
        return "manager_approval", "awaiting_approval"
    if amount < ADMIN_CEILING:
        return "admin_approval", "awaiting_approval"
    return "dual_approval", "awaiting_approval"


def main() -> int:
    if not TRUTH.exists():
        print(f"FAIL: {TRUTH} does not exist")
        return 1
    data = json.loads(TRUTH.read_text())
    entries = data["entries"]
    print(f"truth.json: {len(entries)} entries")

    if len(entries) != 20:
        fail(f"expected 20 entries, found {len(entries)}")

    per_class: dict[str, int] = {}
    files: set[str] = set()
    by_file = {e["file"]: e for e in entries}

    for e in entries:
        f = e["file"]
        cls = e["class"]
        variant = e["variant"]
        per_class[cls] = per_class.get(cls, 0) + 1
        if f in files:
            fail(f"{f}: duplicate file entry")
        files.add(f)

        path = GEN / f
        if not path.exists():
            fail(f"{f}: missing from {GEN}")
            continue
        if path.stat().st_size == 0:
            fail(f"{f}: zero-byte document")
            continue

        text = text_of(path, variant)
        flat = re.sub(r"\s+", " ", text)
        fields = e["fields"]

        # ---- identity of the document matches the truth it is scored against
        if cls == "non_invoice":
            if fields["invoice_number"] or fields["amount"] or fields["invoice_date"]:
                fail(f"{f}: non-invoice truth carries invoice fields")
            if (e["expect"]["status"], e["expect"]["rule_fired"]) != ("rejected", "not_an_invoice"):
                fail(f"{f}: non-invoice must pre-register reject/not_an_invoice")
        else:
            num = fields["invoice_number"] or ""
            if num and num not in flat:
                fail(f"{f}: invoice number {num!r} not printed on the document")
            vendor = fields["vendor_name"]
            if vendor not in flat:
                fail(f"{f}: vendor {vendor!r} not printed on the document")
            iso = fields["invoice_date"]
            if iso:
                y, m, d = iso.split("-")
                months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
                mon = months[int(m) - 1]
                forms = {iso, f"{m}/{d}/{y}", f"{d}/{m}/{y}",
                         f"{d} {mon} {y}", f"{int(d)} {mon} {y}"}
                if not any(x in flat for x in forms):
                    fail(f"{f}: invoice date {iso} not printed in any expected form")

        # ---- arithmetic: clean and high_value must add up, math_error must not
        lines = e["line_items"]
        line_sum = round(sum(li["total"] for li in lines), 2) if lines else 0.0
        total = money(fields["amount"])
        tax = money(fields["tax_amount"]) or 0.0
        if cls in {"clean", "duplicate", "high_value", "unknown_vendor"}:
            if total is not None and abs(line_sum + tax - total) > 0.01:
                fail(f"{f}: printed total {total} != lines {line_sum} + tax {tax}")
        if cls == "math_error":
            if total is not None and abs(line_sum + tax - total) <= 0.01:
                fail(f"{f}: math_error document actually adds up ({line_sum}+{tax}=={total})")

        # ---- routing expectations follow from the amount band
        if cls in {"clean", "duplicate", "high_value", "math_error", "unknown_vendor"}:
            exp = e["expect"]
            if cls in {"math_error", "duplicate"}:
                if (exp["status"], exp["rule_fired"]) != ("needs_review", "validation_failed"):
                    fail(f"{f}: {cls} must pre-register needs_review/validation_failed")
            elif cls == "unknown_vendor":
                if fields["vendor_name"] in SEED_VENDORS:
                    fail(f"{f}: unknown_vendor uses a seeded vendor")
                if exp["rule_fired"] != "new_vendor_verification":
                    fail(f"{f}: unknown_vendor must pre-register new_vendor_verification")
            else:
                band, status = expected_band(total or 0.0)
                if exp["outcome"] != band or exp["status"] != status:
                    fail(f"{f}: {total} should route to {band}/{status}, "
                         f"truth says {exp['outcome']}/{exp['status']}")
                if cls == "high_value" and (total or 0) <= ADMIN_CEILING:
                    fail(f"{f}: high_value document is only {total}")

        # ---- PO-referenced documents must be inside the price tolerance
        po = fields.get("po_number")
        if po and cls in {"clean", "duplicate"}:
            if po not in SEED_POS:
                fail(f"{f}: unknown PO {po}")
            else:
                ref = SEED_POS[po]
                if ref["vendor"] != fields["vendor_name"]:
                    fail(f"{f}: {po} belongs to {ref['vendor']}, document says "
                         f"{fields['vendor_name']}")
                drift = abs((total or 0) - ref["total"]) / ref["total"]
                if drift > PO_TOLERANCE:
                    fail(f"{f}: {drift:.1%} drift from {po} exceeds the {PO_TOLERANCE:.0%} band")
                # Line-by-line: the engine compares unit price AND quantity
                # against the PO, so the corpus must hold the same standard.
                po_lines = {ln["description"].casefold(): ln for ln in ref["lines"]}
                for idx, item in enumerate(e.get("line_items") or []):
                    ref_line = po_lines.get(str(item.get("description", "")).casefold())
                    if ref_line is None:
                        fail(f"{f}: line {idx} '{item.get('description')}' is not on {po}")
                        continue
                    for field, po_value in (
                        ("quantity", ref_line["quantity"]),
                        ("unit_price", ref_line["unit_price"]),
                    ):
                        got = item.get(field)
                        if got is None:
                            fail(f"{f}: line {idx} has no {field}")
                            continue
                        line_drift = abs(got - po_value) / po_value if po_value else abs(got)
                        if line_drift > PO_TOLERANCE:
                            fail(f"{f}: line {idx} {field} {got} is {line_drift:.1%} off "
                                 f"{po} ({po_value}) -- outside the {PO_TOLERANCE:.0%} band")

        # ---- duplicates must point at a document in this corpus
        if cls == "duplicate":
            pair = e.get("pair_with")
            if not pair or pair not in by_file:
                fail(f"{f}: duplicate does not pair with a document in this corpus")
                continue
            orig = by_file[pair]
            if (orig["fields"]["invoice_number"], money(orig["fields"]["amount"])) != (
                    fields["invoice_number"], money(fields["amount"])):
                fail(f"{f}: duplicate does not carry the same number and amount as {pair}")
            if orig["fields"]["vendor_name"] != fields["vendor_name"]:
                fail(f"{f}: duplicate vendor differs from {pair}")
            idx = entries.index(orig)
            if idx > entries.index(e):
                fail(f"{pair} must be listed before its duplicate {f}")

        ok()

    for cls, want in CLASSES.items():
        got = per_class.get(cls, 0)
        if got != want:
            fail(f"class {cls}: expected {want} entries, found {got}")

    print(f"checked {passes} entries against their rendered documents")
    if failures:
        print(f"\n{len(failures)} FAILURES")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
