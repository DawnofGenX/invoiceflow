"""Independent verification of the accuracy corpus (truth.json + PDFs).

This is the reviewer's check, not the generator's: it re-derives the expected
outcome from the corpus itself plus the seeded demo database, and refuses to
accept a truth file that disagrees with the backend's real behaviour.

Run:  backend/.venv/bin/python scripts/verify_corpus.py
Exit: 0 all checks pass, 1 anything failed (each failure printed).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
ACC = ROOT / "backend" / "demo-data" / "accuracy"
TRUTH = ACC / "truth.json"

# Seeded demo data, transcribed from backend/app/api/seed.py (seed_demo_data).
SEED_POS = {
    "PO-1042": {"vendor": "Acme Industrial Supply", "total": 450.00},
    "PO-2210": {"vendor": "Baker Manufacturing", "total": 1200.50},
    "PO-3301": {"vendor": "Cobalt Logistics", "total": 8750.00},
}
SEED_VENDORS = {v["vendor"] for v in SEED_POS.values()} | {
    "Acme Industrial Supply",
    "Baker Manufacturing",
    "Cobalt Logistics",
}

CLASSES = {
    "clean": 5,
    "duplicate": 5,
    "po_mismatch": 5,
    "line_total_tamper": 5,
    "math_error": 5,
    "unknown_vendor": 5,
    "high_value": 5,
    "non_invoice": 5,
}

failures: list[str] = []
notes: list[str] = []


def fail(msg: str) -> None:
    failures.append(msg)


def money(x) -> float:
    if x is None:
        return None  # type: ignore[return-value]
    return round(float(x), 2)


def main() -> int:
    if not TRUTH.exists():
        print(f"FAIL: {TRUTH} does not exist")
        return 1
    data = json.loads(TRUTH.read_text())
    entries = data["entries"] if isinstance(data, dict) and "entries" in data else data
    if not isinstance(entries, list):
        print("FAIL: truth.json is neither a list nor {entries: [...]}")
        return 1

    print(f"truth.json: {len(entries)} entries")
    if len(entries) != 40:
        fail(f"expected 40 entries, found {len(entries)}")

    per_class: dict[str, int] = {}
    seen_files: set[str] = set()
    vendors_used: list[str] = []
    invoice_numbers: list[str] = []

    for e in entries:
        f = e.get("file", "?")
        cls = e.get("class")
        per_class[cls] = per_class.get(cls, 0) + 1
        if f in seen_files:
            fail(f"{f}: duplicate file entry")
        seen_files.add(f)

        pdf = ACC / f  # truth paths are already relative to the corpus root
        if not pdf.exists():
            fail(f"{f}: missing from {ACC}")
            continue
        if pdf.stat().st_size == 0:
            fail(f"{f}: zero-byte PDF")
        if pdf.stat().st_size > 400_000:
            fail(f"{f}: {pdf.stat().st_size} bytes exceeds 400KB budget")
        text = ""
        if e.get("variant") == "scan":
            try:
                with Image.open(pdf) as im:
                    im.verify()
                with Image.open(pdf) as im:
                    w, h = im.size
                if min(w, h) < 1000:
                    fail(f"{f}: scan is only {w}x{h} — too low to be a realistic scan")
            except Exception as exc:  # noqa: BLE001 - report and continue
                fail(f"{f}: unreadable image ({exc})")
                continue
        else:
            try:
                reader = PdfReader(str(pdf))
                if len(reader.pages) < 1:
                    fail(f"{f}: no pages")
                text = "\n".join(pg.extract_text() or "" for pg in reader.pages)
            except Exception as exc:  # noqa: BLE001 - report and continue
                fail(f"{f}: unreadable PDF ({exc})")
                continue
            if not text.strip():
                fail(f"{f}: PDF has an empty text layer (backend would 422 it)")

        fields = e.get("fields") or {}
        expect = e.get("expect") or {}
        outcome = expect.get("outcome")
        rule = expect.get("rule_fired")
        amount = money(fields.get("amount"))
        vendor = (fields.get("vendor_name") or "").strip()
        po = (fields.get("po_number") or "").strip()
        numbered = fields.get("invoice_number")
        if numbered:
            invoice_numbers.append(str(numbered))
        vendors_used.append(vendor)

        # The document must actually carry the values the scorer will compare
        # against, otherwise a low accuracy score means "bad PDF", not "bad model".
        if e.get("variant") == "text" and text:
            flat = " ".join(text.split()).lower()
            if numbered and str(numbered).strip().lower() not in flat:
                fail(f"{f}: invoice number {numbered!r} absent from the PDF text layer")
            if vendor and vendor.lower() not in flat:
                fail(f"{f}: vendor {vendor!r} absent from the PDF text layer")
            if amount is not None:
                cands = {f"{amount:,.2f}", f"{amount:.2f}", f"{amount:,.0f}", f"{amount:.0f}"}
                if not any(c in flat for c in cands):
                    fail(f"{f}: amount {amount} absent from the PDF text layer")

        valid_outcomes = {
            "auto_approve",
            "manager_approval",
            "admin_approval",
            "dual_approval",
            "hold_review",
            "reject",
        }
        if outcome not in valid_outcomes:
            fail(f"{f}: outcome {outcome!r} not one of {sorted(valid_outcomes)}")
        if not rule:
            fail(f"{f}: expect.rule_fired is empty")

        # --- class-specific re-derivation -------------------------------
        if cls == "clean":
            if po not in SEED_POS:
                fail(f"{f}: clean case references PO {po!r} which is not seeded "
                     f"({sorted(SEED_POS)})")
            elif SEED_POS[po]["vendor"] != vendor:
                fail(f"{f}: clean case vendor {vendor!r} != PO {po} vendor "
                     f"{SEED_POS[po]['vendor']!r}")
            if amount is None:
                fail(f"{f}: clean case has no amount")
            else:
                want = "auto_approve" if amount < 500 else "manager_approval"
                if amount >= 5000:
                    want = "admin_approval" if amount < 10000 else "dual_approval"
                if outcome != want:
                    fail(f"{f}: clean ${amount} should route {want}, truth says {outcome}")
                if po in SEED_POS and abs(amount - SEED_POS[po]["total"]) > 0.02 * max(
                    1.0, SEED_POS[po]["total"]
                ):
                    fail(
                        f"{f}: clean amount ${amount} is more than 2% off PO {po} "
                        f"total ${SEED_POS[po]['total']} — that is a po_mismatch"
                    )
        elif cls == "po_mismatch":
            if po in SEED_POS and amount is not None:
                want_total = SEED_POS[po]["total"]
                delta = abs(amount - want_total) / max(1.0, want_total)
                if not 0.05 <= delta <= 0.40:
                    notes.append(
                        f"{f}: po_mismatch delta {delta:.1%} vs PO {po} (expected 8-25%)"
                    )
            if outcome != "hold_review":
                fail(f"{f}: po_mismatch should end hold_review, truth says {outcome}")
        elif cls == "unknown_vendor":
            if vendor in SEED_VENDORS:
                fail(f"{f}: unknown_vendor uses seeded vendor {vendor!r} — not unknown")
            if outcome != "manager_approval":
                fail(f"{f}: unknown_vendor should route manager_approval, "
                     f"truth says {outcome}")
        elif cls == "high_value":
            if amount is None or not 10_000 <= amount <= 48_000:
                fail(f"{f}: high_value amount {amount} outside $10,000-$48,000")
            if outcome != "dual_approval":
                fail(f"{f}: high_value should route dual_approval, truth says {outcome}")
        elif cls == "math_error":
            li = e.get("line_items") or []
            if not li:
                fail(f"{f}: math_error has no line_items")
            else:
                s = round(sum(money(x.get("total")) or 0 for x in li), 2)
                tax = money(fields.get("tax_amount")) or 0.0
                if amount is not None and abs((s + tax) - amount) < 1.0:
                    fail(f"{f}: math_error: subtotal {s} + tax {tax} == total {amount}; "
                         f"no arithmetic defect present")
        elif cls == "line_total_tamper":
            li = e.get("line_items") or []
            bad = 0
            for x in li:
                q, u, t = money(x.get("quantity")), money(x.get("unit_price")), money(
                    x.get("total")
                )
                if None in (q, u, t):
                    continue
                if abs(q * u - t) > max(0.02, 0.03 * max(1.0, t)):
                    bad += 1
            if bad == 0:
                fail(f"{f}: line_total_tamper: every qty*unit_price matches its total")
        elif cls == "duplicate":
            pair = e.get("pair_with")
            if not pair:
                fail(f"{f}: duplicate has no pair_with")
            elif pair == f:
                fail(f"{f}: duplicate pairs with itself")
            else:
                found = [q for q in ACC.rglob(Path(pair).stem + ".*")]
                if not found:
                    fail(f"{f}: duplicate pair_with {pair!r} missing from corpus")
        elif cls == "non_invoice":
            if outcome not in {"reject", "hold_review"}:
                fail(f"{f}: non_invoice should end reject/hold_review, truth says {outcome}")

    for cls, want in CLASSES.items():
        got = per_class.get(cls, 0)
        if got != want:
            fail(f"class {cls}: expected {want} entries, found {got}")
    extra = set(per_class) - set(CLASSES)
    if extra:
        fail(f"unexpected classes: {sorted(extra)}")

    # Ordering hazards the driver must handle (reported, not fatal):
    uniq_unknown = {v for v, c in zip(vendors_used, [e["class"] for e in entries])
                    if c == "unknown_vendor"}
    if len(uniq_unknown) < per_class.get("unknown_vendor", 0):
        fail(
            "unknown_vendor cases reuse vendor names "
            f"({len(uniq_unknown)} distinct for {per_class.get('unknown_vendor', 0)} files); "
            "only the first upload of a name counts as a new vendor, so later files would "
            "silently change class"
        )
    dup_numbers = {n for n in invoice_numbers if invoice_numbers.count(n) > 1}
    if not dup_numbers:
        notes.append(
            "no repeated invoice_number found: duplicate class must reuse the pair's "
            "number or the duplicate_check rule cannot fire"
        )

    # scan variants
    scans = sorted((ACC / "scans").glob("*.png")) if (ACC / "scans").exists() else []
    if len(scans) < 20:
        fail(f"scans/: expected >=20 PNGs, found {len(scans)}")
    for p in scans:
        if p.stat().st_size == 0:
            fail(f"{p.name}: zero-byte scan")
    scan_variants = sum(1 for e in entries if e.get("variant") == "scan")
    if scan_variants < 20:
        fail(f"variants: {scan_variants} entries marked scan, expected >=20")

    print(f"classes: {per_class}")
    print(f"distinct unknown vendors: {len(uniq_unknown)}  repeated invoice numbers: "
          f"{sorted(dup_numbers)}")
    print(f"scans: {len(scans)} PNGs, {scan_variants} scan variants in truth")
    for n in notes:
        print(f"NOTE: {n}")
    if failures:
        print(f"\n{len(failures)} FAILURE(S):")
        for f_ in failures:
            print(" -", f_)
        return 1
    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
