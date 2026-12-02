#!/usr/bin/env python3
"""Build the *generalization* corpus: 20 documents the pipeline has never seen.

The 40-document accuracy corpus in ``backend/demo-data/accuracy`` is the corpus
the defect fixes were designed against, so a perfect score there is expected and
not evidence of anything. This script builds a second, independent set from the
same *generator machinery* (so the documents are equally reproducible) but with
fresh invoice numbers, dates, amounts, layouts and vendors.

It is deliberately published with the pre-registered expectations written into
``truth.json`` before the run: three of the four non-invoice documents are plain
text documents that must be rejected, the fourth is a text-layer remittance
advice, and no expectation is edited after the fact. Whatever the run produces
is what gets reported.

Usage:
    python3 scripts/make_generalization.py [--out backend/demo-data/generalization]

Composition (20 entries, 6 classes):
    clean            6   three seeded vendors, PO-referenced, inside the 5% band
    duplicate        2   exact re-submission of a clean document
    high_value       2   known vendor, no PO, above $10,000 -> dual approval
    math_error       4   line items do not add up to the printed total
    unknown_vendor   2   vendors with no history -> manual verification
    non_invoice      4   purchase order, credit note, delivery note, remittance

Two of the documents use the ``statement`` layout, which prints no due date at
all; their expected ``due_date`` is null, and the pipeline is expected to leave
it null rather than invent one.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import shutil
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "backend" / "demo-data" / "generalization"
SEED = 20261207

# Reuse the renderers from the original generator instead of copying them.
_spec = importlib.util.spec_from_file_location(
    "make_corpus_lib", ROOT / "scripts" / "make_corpus.py"
)
_mc = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
# dataclasses resolve annotations through sys.modules[cls.__module__]: register
# the module before executing it or Doc/Line construction blows up.
sys.modules["make_corpus_lib"] = _mc
_spec.loader.exec_module(_mc)  # type: ignore[union-attr]

Doc = _mc.Doc
Line = _mc.Line
render = _mc.render
_fmt_date = _mc._fmt_date

from reportlab.lib.pagesizes import letter  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

VENDORS = _mc.VENDORS          # acme / baker / cobalt: seeded, with POs
NEW_VENDORS = _mc.NEW_VENDORS  # nova / trident: no history, no PO

# Upload order mirrors the original corpus: duplicates must see their originals.
UPLOAD_ORDER = ["clean", "duplicate", "high_value", "math_error",
                "unknown_vendor", "non_invoice"]

NON_INVOICE_BODY = {
    "gen_non_01": [
        "Acknowledgement of purchase order PO-1042.",
        "Quantity 9 Steel Bracket acknowledged for dispatch on 2026-03-02.",
        "This document confirms the order. No payment is requested.",
    ],
    "gen_non_02": [
        "Credit note CN-2026-0042 raised against invoice INV-2026-3002.",
        "Refund amount          118.00",
        "A credit will appear on the next statement. No payment is due.",
    ],
    "gen_non_03": [
        "Carton 4   Freight documents   1.9 kg",
        "Carton 5   Pallet strapping    5.4 kg",
        "Delivered in good condition. No charges are stated on this note.",
    ],
    "gen_non_04": [
        "We confirm that payment of the referenced balance has been released by wire.",
        "No amount is due. Please do not raise a duplicate invoice.",
    ],
}


def render_non_invoice(doc: Doc, path: Path) -> None:
    """Same shape as make_corpus.render_non_invoice, body keyed by this corpus."""
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    width, height = letter
    left = 20 * mm
    name, addr1, addr2 = doc.vendor
    c.setTitle(doc.title)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(left, height - 28 * mm, doc.title)
    c.setFont("Helvetica", 9)
    c.drawString(left, height - 38 * mm, name)
    c.drawString(left, height - 43 * mm, f"{addr1}, {addr2}")
    if doc.po_number:
        c.drawString(left, height - 50 * mm, f"Order reference: {doc.po_number}")
    c.drawString(left, height - 57 * mm,
                 f"Document date: {_fmt_date(doc.invoice_date, 'iso')}")
    y = height - 72 * mm
    c.setFont("Courier", 9)
    for line in NON_INVOICE_BODY[doc.stem]:
        c.drawString(left, y, line)
        y -= 6 * mm
    c.setFont("Helvetica", 7)
    c.drawString(left, 24 * mm, "Reference document only.")
    c.showPage()
    c.save()


def build() -> list[tuple[Doc, dict]]:
    """Every document plus its pre-registered expectation."""
    d = D
    out: list[tuple[Doc, dict]] = []

    def add(doc: Doc, outcome: str, status: str, rule: str) -> None:
        out.append((doc, {"outcome": outcome, "status": status, "rule_fired": rule}))

    auto = ("auto_approve", "payment_scheduled", "auto_approve")
    manager = ("manager_approval", "awaiting_approval", "manager")
    admin = ("admin_approval", "awaiting_approval", "admin")
    dual = ("dual_approval", "awaiting_approval", "dual")
    review = ("hold_review", "needs_review", "validation_failed")
    vendor_new = ("manager_approval", "awaiting_approval", "new_vendor_verification")
    reject = ("reject", "rejected", "not_an_invoice")

    # ---- clean: same POs as the seeded ones, prices inside the 5% band ----
    add(Doc(stem="gen_clean_01", cls="clean", layout="classic", vendor=VENDORS["acme"],
            invoice_number="INV-2026-3001", invoice_date="2026-03-02",
            due_date="2026-04-01", po_number="PO-1042",
            lines=[Line("Steel Bracket", d("10"), d("14.78"), d("147.80")),
                   Line("Hex Bolts M8", d("200"), d("1.49"), d("298.00"))],
            total=d("445.80"),
            notes="Clean: same 10 / 200 quantities as PO-1042, 1.4% below its "
                  "unit prices, $445.80 auto-approves."), *auto)
    add(Doc(stem="gen_clean_02", cls="clean", layout="modern", vendor=VENDORS["acme"],
            invoice_number="INV-2026-3002", invoice_date="2026-03-03",
            due_date="2026-04-02", po_number="PO-1042",
            lines=[Line("Steel Bracket", d("10"), d("15.00"), d("150.00")),
                   Line("Hex Bolts M8", d("200"), d("1.54"), d("308.00"))],
            total=d("458.00"),
            notes="Clean: PO-1042 quantities (10 / 200), Hex Bolts 2.7% above its "
                  "unit price, $458 auto-approves."), *auto)
    add(Doc(stem="gen_clean_03", cls="clean", layout="compact", vendor=VENDORS["baker"],
            invoice_number="INV-2026-3003", invoice_date="2026-03-04",
            due_date="2026-04-03", po_number="PO-2210",
            lines=[Line("Aluminum Sheet 4x8", d("5"), d("236.00"), d("1180.00"))],
            total=d("1180.00"),
            notes="Clean, 1.7% below the PO price, manager band."), *manager)
    add(Doc(stem="gen_clean_04", cls="clean", layout="letterhead", vendor=VENDORS["baker"],
            invoice_number="INV-2026-3004", invoice_date="2026-03-05",
            due_date="2026-04-04", po_number="PO-2210",
            lines=[Line("Aluminum Sheet 4x8", d("5"), d("249.00"), d("1245.00"))],
            total=d("1245.00"),
            notes="Clean, 3.7% over the PO price, manager band."), *manager)
    add(Doc(stem="gen_clean_05", cls="clean", layout="classic", vendor=VENDORS["cobalt"],
            invoice_number="INV-2026-3005", invoice_date="2026-03-06",
            due_date="2026-04-05", po_number="PO-3301",
            lines=[Line("Freight - LTL shipment", d("1"), d("8450.00"), d("8450.00"))],
            total=d("8450.00"),
            notes="Clean, 3.4% below the PO price, admin band."), *admin)
    # statement layout prints no due date at all: expect null, not a guess.
    add(Doc(stem="gen_clean_06", cls="clean", layout="statement", vendor=VENDORS["cobalt"],
            invoice_number="INV-2026-3006", invoice_date="2026-03-09",
            due_date=None, po_number="PO-3301",
            lines=[Line("Freight - LTL shipment", d("1"), d("9080.00"), d("9080.00"))],
            total=d("9080.00"),
            notes=("Clean, 3.8% over the PO price, admin band, statement layout: the "
                   "document prints no due date, so the expected due date is null.")), *admin)

    # ---- duplicate: the same invoice arriving again ----
    add(Doc(stem="gen_dup_01", cls="duplicate", layout="modern", vendor=VENDORS["baker"],
            invoice_number="INV-2026-3003", invoice_date="2026-03-04",
            due_date="2026-04-03", po_number="PO-2210", pair_with="gen_clean_03",
            lines=[Line("Aluminum Sheet 4x8", d("5"), d("236.00"), d("1180.00"))],
            total=d("1180.00"),
            notes="Exact re-submission of gen_clean_03 in another layout."), *review)
    add(Doc(stem="gen_dup_02", cls="duplicate", layout="letterhead", vendor=VENDORS["cobalt"],
            invoice_number="INV-2026-3005", invoice_date="2026-03-06",
            due_date="2026-04-05", po_number="PO-3301", pair_with="gen_clean_05",
            lines=[Line("Freight - LTL shipment", d("1"), d("8450.00"), d("8450.00"))],
            total=d("8450.00"),
            notes="Exact re-submission of gen_clean_05 in another layout."), *review)

    # ---- high_value: known vendor, no PO, above $10,000 ----
    add(Doc(stem="gen_high_01", cls="high_value", layout="classic", vendor=VENDORS["cobalt"],
            invoice_number="INV-2026-4001", invoice_date="2026-03-10",
            due_date="2026-04-09", po_number=None,
            lines=[Line("Container demurrage - March", d("1"), d("11650.00"), d("11650.00"))],
            total=d("11650.00"),
            notes="No PO quoted, above $10,000, inside 3x Cobalt's average: dual approval."), *dual)
    add(Doc(stem="gen_high_02", cls="high_value", layout="modern", vendor=VENDORS["cobalt"],
            invoice_number="INV-2026-4002", invoice_date="2026-03-11",
            due_date="2026-04-10", po_number=None,
            lines=[Line("Reefer monitoring - March", d("1"), d("14900.00"), d("14900.00"))],
            total=d("14900.00"),
            notes="No PO quoted, above $10,000, inside 3x Cobalt's average: dual approval."), *dual)

    # ---- math_error: the arithmetic on the document is wrong ----
    add(Doc(stem="gen_math_01", cls="math_error", layout="classic", vendor=VENDORS["acme"],
            invoice_number="INV-2026-5001", invoice_date="2026-03-12",
            due_date="2026-04-11", po_number="PO-1042",
            lines=[Line("Steel Bracket", d("10"), d("15.00"), d("150.00")),
                   Line("Hex Bolts M8", d("200"), d("1.50"), d("300.00"))],
            total=d("472.00"),
            notes="Lines sum to 450.00, the document states 472.00."), *review)
    add(Doc(stem="gen_math_02", cls="math_error", layout="modern", vendor=VENDORS["baker"],
            invoice_number="INV-2026-5002", invoice_date="2026-03-13",
            due_date="2026-04-12", po_number="PO-2210",
            lines=[Line("Aluminum Sheet 4x8", d("5"), d("240.10"), d("1200.50"))],
            total=d("1230.50"),
            notes="One line at 1200.50, the document states 1230.50."), *review)
    add(Doc(stem="gen_math_03", cls="math_error", layout="compact", vendor=VENDORS["cobalt"],
            invoice_number="INV-2026-5003", invoice_date="2026-03-16",
            due_date="2026-04-15", po_number="PO-3301",
            lines=[Line("Freight - LTL shipment", d("1"), d("8750.00"), d("8750.00"))],
            total=d("9200.00"), tax=d("350.00"),
            notes="8750.00 + 350.00 tax is 9100.00, the document states 9200.00."), *review)
    add(Doc(stem="gen_math_04", cls="math_error", layout="letterhead", vendor=VENDORS["acme"],
            invoice_number="INV-2026-5004", invoice_date="2026-03-17",
            due_date="2026-04-16", po_number="PO-1042",
            lines=[Line("Steel Bracket", d("10"), d("15.00"), d("150.00")),
                   Line("Hex Bolts M8", d("200"), d("1.50"), d("300.00"))],
            total=d("450.00"), tax=d("22.50"),
            notes="450.00 + 22.50 tax is 472.50, the document states 450.00."), *review)

    # ---- unknown_vendor: no history, so no automatic settlement ----
    add(Doc(stem="gen_unknown_01", cls="unknown_vendor", layout="classic",
            vendor=NEW_VENDORS["nova"], invoice_number="INV-2026-6001",
            invoice_date="2026-03-18", due_date="2026-04-17", po_number=None,
            lines=[Line("Servo actuator", d("2"), d("144.75"), d("289.50"))],
            total=d("289.50"),
            notes="Vendor has no history: held for verification even though $289.50 is small."), *vendor_new)
    add(Doc(stem="gen_unknown_02", cls="unknown_vendor", layout="modern",
            vendor=NEW_VENDORS["trident"], invoice_number="INV-2026-6002",
            invoice_date="2026-03-19", due_date="2026-04-18", po_number=None,
            lines=[Line("Anchor bolt assembly", d("3"), d("716.67"), d("2150.01"))],
            total=d("2150.01"),
            notes="Vendor has no history: held for verification in the manager band."), *vendor_new)

    # ---- non_invoice: documents that must not be booked ----
    add(Doc(stem="gen_non_01", cls="non_invoice", layout="statement", vendor=VENDORS["acme"],
            invoice_number=None, invoice_date="2026-03-20", due_date=None,
            po_number="PO-1042", lines=[], total=d("0"), title="PURCHASE ORDER",
            notes="Supplier acknowledgement of a PO: no invoice number, no payment demand."), *reject)
    add(Doc(stem="gen_non_02", cls="non_invoice", layout="classic", vendor=VENDORS["baker"],
            invoice_number=None, invoice_date="2026-03-23", due_date=None,
            po_number=None, lines=[], total=d("0"), title="CREDIT NOTE",
            notes="Credit note for a refund: money moves the other way, not a payable."), *reject)
    add(Doc(stem="gen_non_03", cls="non_invoice", layout="letterhead", vendor=VENDORS["cobalt"],
            invoice_number=None, invoice_date="2026-03-24", due_date=None,
            po_number="PO-3301", lines=[], total=d("0"), title="DELIVERY NOTE",
            notes="Delivery note listing cartons and weights; no charges are stated."), *reject)
    add(Doc(stem="gen_non_04", cls="non_invoice", layout="compact",
            vendor=NEW_VENDORS["nova"], invoice_number=None, invoice_date="2026-03-25",
            due_date=None, po_number=None, lines=[], total=d("0"), title="REMITTANCE ADVICE",
            notes=("Advice that a payment was already released: no amount due and no "
                   "invoice number.")), *reject)

    return out


def fields_for(doc: Doc) -> dict:
    non_invoice = doc.cls == "non_invoice"
    return {
        "vendor_name": doc.vendor[0],
        "invoice_number": None if non_invoice else doc.invoice_number,
        "amount": None if non_invoice else float(doc.total),
        "currency": None if non_invoice else doc.currency,
        "tax_amount": (None if non_invoice else
                       (float(doc.tax) if doc.tax is not None else None)),
        "invoice_date": None if non_invoice else doc.invoice_date,
        "due_date": None if non_invoice else doc.due_date,
        "po_number": None if non_invoice else doc.po_number,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    out = Path(args.out).resolve()
    invoices = out / "invoices"
    scans = out / "scans"

    for d in (invoices, scans):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    docs = build()
    rng = random.Random(SEED)
    order = [doc for doc, _ in docs]
    rng.shuffle(order)
    scan_stems = {doc.stem for doc in order[:8]}

    entries = []
    targets: dict[str, str] = {}
    for doc, expect in docs:
        doc.variant = "scan" if doc.stem in scan_stems else "text"
        if doc.variant == "scan":
            staged = invoices / doc.filename
            if doc.cls == "non_invoice":
                render_non_invoice(doc, staged)
            else:
                render(doc, staged)
            subprocess.run(
                ["pdftoppm", "-r", "200", "-png", "-singlefile",
                 str(staged), str(scans / doc.stem)],
                check=True,
            )
            staged.unlink()
            target = f"scans/{doc.stem}.png"
        else:
            if doc.cls == "non_invoice":
                render_non_invoice(doc, invoices / doc.filename)
            else:
                render(doc, invoices / doc.filename)
            target = f"invoices/{doc.filename}"
        targets[doc.stem] = target
        entries.append((doc, expect, target))

    truth_entries = []
    for doc, expect, target in entries:
        truth_entries.append({
            "file": target,
            "class": doc.cls,
            "variant": doc.variant,
            "template": doc.layout,
            "pair_with": targets[doc.pair_with] if doc.pair_with else None,
            "fields": fields_for(doc),
            "line_items": [] if doc.cls == "non_invoice" else [
                {"description": ln.description, "quantity": float(ln.quantity),
                 "unit_price": float(ln.unit_price), "total": float(ln.total)}
                for ln in doc.lines
            ],
            "expect": expect,
            "notes": doc.notes,
        })
    entries = truth_entries

    truth = {
        "corpus": "invoiceflow-generalization",
        "version": 1,
        "seed": SEED,
        "generated_by": "scripts/make_generalization.py",
        "database": "fresh database: POST /api/seed/ once, then upload every entry",
        "upload_order": UPLOAD_ORDER,
        "variants": {
            "text": sum(1 for e in entries if e["variant"] == "text"),
            "scan": sum(1 for e in entries if e["variant"] == "scan"),
        },
        "entries": entries,
    }
    truth_path = out / "truth.json"
    truth_path.write_text(json.dumps(truth, indent=2) + "\n")

    # aggregate hash so a third party can prove they scored the same bytes
    h = hashlib.sha256()
    for folder in ("invoices", "scans"):
        for f in sorted((out / folder).glob("*")):
            h.update(f.name.encode())
            h.update(f.read_bytes())
    print(f"wrote {len(entries)} entries -> {truth_path}")
    print(f"  invoices/: {len(list(invoices.glob('*.pdf')))} pdf")
    print(f"  scans/:    {len(list(scans.glob('*.png')))} png")
    print(f"  aggregate sha256: {h.hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
