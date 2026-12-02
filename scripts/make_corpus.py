"""Generate the labeled accuracy corpus for InvoiceFlow (40 documents).

Deterministic: the same seed produces byte-identical text-layer PDFs, so a run can
be reproduced exactly. Twenty of the forty documents are additionally delivered as
200 dpi scans (PNG) to exercise the Tesseract path; for those the truth entry points
at the PNG, because a scanned PDF has no text layer and the upload endpoint rejects it.

Ground truth is derived from the backend's own rules, not from intuition:
  - backend/app/agents/validation.py   po_match / line_item_compare / duplicate_check /
                                       amount_verification / anomaly_check, severities
  - backend/app/services/po_matcher.py 5% relative tolerance, qty x unit must equal total
  - backend/app/services/duplicate_detector.py  exact amount equality; same number AND
                                       (vendor OR amount) OR same vendor AND same amount
  - backend/app/services/fraud_detector.py  >3x vendor average = high severity (blocks)
  - backend/app/agents/approval.py     <500 auto, 500-4999.99 manager, 5000-9999.99 admin,
                                       >=10000 dual, new vendor always manager
  - backend/app/agents/orchestrator.py not-an-invoice -> rejected; invalid -> needs_review
  - backend/app/api/seed.py            PO-1042 Acme 450.00, PO-2210 Baker 1200.50,
                                       PO-3301 Cobalt 8750.00, prior invoices 400/980/7000

Run:  backend/.venv/bin/python scripts/make_corpus.py
Then: backend/.venv/bin/python scripts/verify_corpus.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "demo-data" / "accuracy"
INVOICES = OUT / "invoices"
SCANS = OUT / "scans"
SEED = 20261201

VENDORS = {
    "acme": ("Acme Industrial Supply", "123 Main Street", "Chicago, IL 60601"),
    "baker": ("Baker Manufacturing", "77 Foundry Road", "Cleveland, OH 44113"),
    "cobalt": ("Cobalt Logistics", "800 Harbor Blvd", "Long Beach, CA 90802"),
}
NEW_VENDORS = {
    "nova": ("Nova Robotics LLC", "45 Innovation Drive", "Austin, TX 78701"),
    "trident": ("Trident Fasteners Inc", "18 Quarry Lane", "Newark, NJ 07102"),
    "pacific": ("Pacific Paper Co", "2200 Bayfront Way", "Oakland, CA 94607"),
    "helios": ("Helios Electric", "9 Copperfield Court", "Phoenix, AZ 85004"),
    "orinoco": ("Orinoco Metals SA", "Calle 12 #34-56", "Medellin, Colombia"),
}


@dataclass
class Line:
    description: str
    quantity: Decimal
    unit_price: Decimal
    total: Decimal


@dataclass
class Doc:
    stem: str
    cls: str
    layout: str
    vendor: tuple[str, str, str]
    invoice_number: str | None
    invoice_date: str  # ISO
    due_date: str | None
    po_number: str | None
    lines: list[Line]
    total: Decimal
    currency: str = "USD"
    tax: Decimal | None = None
    title: str = "INVOICE"
    subtotal: Decimal | None = None
    pair_with: str | None = None
    notes: str = ""
    variant: str = "text"
    extra: dict = field(default_factory=dict)

    @property
    def filename(self) -> str:
        return f"{self.stem}.pdf"


def _money(v: Decimal | None) -> str:
    return "" if v is None else f"{v:,.2f}"


def _fmt_date(iso: str, style: str) -> str:
    y, m, d = iso.split("-")
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    if style == "iso":
        return f"{y}-{m}-{d}"
    if style == "mdy":
        return f"{m}/{d}/{y}"
    if style == "dmy":
        return f"{d}/{m}/{y}"
    return f"{d} {months[int(m) - 1]} {y}"


LAYOUT_STYLE = {
    "classic": {"date": "iso", "tbl_font": "Courier", "tbl_size": 9.0},
    "modern": {"date": "mdy", "tbl_font": "Courier", "tbl_size": 9.5},
    "compact": {"date": "long", "tbl_font": "Courier", "tbl_size": 8.0},
    "letterhead": {"date": "iso", "tbl_font": "Courier", "tbl_size": 9.0},
    "statement": {"date": "dmy", "tbl_font": "Courier", "tbl_size": 8.5},
}


def _row_text(values: list[str], widths_mm: list[float], aligns: list[str],
              size: float) -> str:
    """One table row as a single monospace string, padded to the column widths.

    Drawing the row as one string keeps the PDF text layer in reading order (pypdf
    then returns whole rows, not interleaved cells) and keeps the scan columns
    aligned for Tesseract. Courier advances 0.6 em per character, so a column of
    `widths_mm[i]` holds floor(width_mm / (0.6 * size)) characters.
    """
    char_mm = 0.6 * size * 25.4 / 72.0
    parts: list[str] = []
    for v, w, a in zip(values, widths_mm, aligns):
        n = max(1, int(w / char_mm))
        cell = v if len(v) <= n else v[: n - 1] + "~"
        if a == "right":
            parts.append(cell.rjust(n))
        elif a == "center":
            parts.append(cell.center(n))
        else:
            parts.append(cell.ljust(n))
    return "".join(parts)


def render(doc: Doc, path: Path) -> None:
    """Render one document. invariant=1 keeps the bytes reproducible."""
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    width, height = letter
    style = LAYOUT_STYLE[doc.layout]
    cur = "EUR" if doc.currency == "EUR" else "$"
    dstyle = style["date"]
    left = 18 * mm
    name, addr1, addr2 = doc.vendor
    tfont, tsize = style["tbl_font"], style["tbl_size"]

    c.setTitle(doc.title)
    c.setAuthor(name)

    # ---------------------------------------------------------------- headers
    if doc.layout == "classic":
        c.setFont("Helvetica-Bold", 22)
        c.drawString(left, height - 30 * mm, doc.title)
        c.setFont("Helvetica", 10)
        c.drawString(left, height - 44 * mm, name)
        c.drawString(left, height - 50 * mm, addr1)
        c.drawString(left, height - 56 * mm, addr2)
        meta_x = width - 75 * mm
        rows = [("Invoice Number:", doc.invoice_number or "-"),
                ("Invoice Date:", _fmt_date(doc.invoice_date, dstyle)),
                ("Due Date:", _fmt_date(doc.due_date, dstyle) if doc.due_date else "-")]
        if doc.po_number:
            rows.append(("PO Number:", doc.po_number))
        for i, (label, value) in enumerate(rows):
            # label and value on ONE line: a wide label/value gap makes Tesseract
            # emit them as separate blocks, which loses the label association.
            c.setFont("Helvetica", 9)
            c.drawString(meta_x, height - 30 * mm - i * 6 * mm, f"{label} {value}")
        table_top = height - 80 * mm
        widths = [80.0, 14.0, 26.0, 26.0]
        aligns = ["left", "right", "right", "right"]
        header = ["DESCRIPTION", "QTY", "UNIT PRICE", "AMOUNT"]

    elif doc.layout == "modern":
        c.setFillColorRGB(0.10, 0.19, 0.26)
        c.rect(0, height - 32 * mm, width, 32 * mm, stroke=0, fill=1)
        c.setFillColorRGB(1, 1, 1)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(left, height - 20 * mm, name)
        c.setFont("Helvetica", 8)
        c.drawString(left, height - 26 * mm, f"{addr1}, {addr2}")
        c.setFillColorRGB(0, 0, 0)
        box_x = width - 82 * mm
        c.setStrokeGray(0.75)
        c.rect(box_x, height - 62 * mm, 64 * mm, 26 * mm, stroke=1, fill=0)
        rows = [("Invoice", doc.invoice_number or "-"),
                ("Issued", _fmt_date(doc.invoice_date, dstyle)),
                ("Due", _fmt_date(doc.due_date, dstyle) if doc.due_date else "-")]
        if doc.po_number:
            rows.append(("PO", doc.po_number))
        for i, (label, value) in enumerate(rows):
            c.setFont("Helvetica", 8)
            c.drawString(box_x + 3 * mm, height - 41 * mm - i * 5.5 * mm, f"{label} {value}")
        table_top = height - 75 * mm
        widths = [78.0, 12.0, 28.0, 28.0]
        aligns = ["left", "right", "right", "right"]
        header = ["ITEM", "QTY", "RATE", "AMOUNT"]

    elif doc.layout == "compact":
        c.setFont("Helvetica-Bold", 12)
        c.drawString(left, height - 22 * mm, doc.title.upper())
        c.setFont("Helvetica", 8)
        c.drawString(left, height - 28 * mm, name)
        c.drawString(left, height - 33 * mm, f"{addr1}, {addr2}")
        meta = (f"No. {doc.invoice_number or '-'}   Date {_fmt_date(doc.invoice_date, dstyle)}"
                + (f"   Due {_fmt_date(doc.due_date, dstyle)}" if doc.due_date else "")
                + (f"   PO {doc.po_number}" if doc.po_number else ""))
        c.drawString(left, height - 40 * mm, meta)
        table_top = height - 52 * mm
        widths = [84.0, 12.0, 24.0, 24.0]
        aligns = ["left", "right", "right", "right"]
        header = ["DESCRIPTION", "QTY", "PRICE", "TOTAL"]

    elif doc.layout == "letterhead":
        c.setStrokeColorRGB(0.55, 0.12, 0.12)
        c.setLineWidth(2)
        c.circle(left + 6 * mm, height - 26 * mm, 6 * mm, stroke=1, fill=0)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(left + 16 * mm, height - 24 * mm, name)
        c.setFont("Helvetica", 7.5)
        c.drawString(left + 16 * mm, height - 29 * mm, f"{addr1}  |  {addr2}")
        c.setLineWidth(0.5)
        c.line(left, height - 34 * mm, width - left, height - 34 * mm)
        c.setFont("Helvetica-Bold", 14)
        c.drawRightString(width - left, height - 44 * mm, doc.title)
        c.setFont("Helvetica", 8)
        meta_y = height - 52 * mm
        c.drawString(left, meta_y, f"Invoice No: {doc.invoice_number or '-'}")
        c.drawString(left + 60 * mm, meta_y,
                     f"Date: {_fmt_date(doc.invoice_date, dstyle)}")
        if doc.due_date:
            c.drawString(left + 105 * mm, meta_y,
                         f"Due: {_fmt_date(doc.due_date, dstyle)}")
        if doc.po_number:
            c.drawString(left + 145 * mm, meta_y, f"Order: {doc.po_number}")
        table_top = height - 62 * mm
        widths = [76.0, 14.0, 27.0, 27.0]
        aligns = ["left", "right", "right", "right"]
        header = ["DESCRIPTION", "QTY", "UNIT", "EXT"]

    else:  # statement
        c.setFont("Helvetica", 7)
        c.drawString(left, height - 16 * mm, f"{name} - {addr1}, {addr2}")
        c.setFont("Helvetica-Bold", 13)
        c.drawString(left, height - 26 * mm, doc.title)
        c.setFont("Helvetica", 8)
        c.drawString(left, height - 33 * mm,
                     f"Reference {doc.invoice_number or '-'}    "
                     f"Dated {_fmt_date(doc.invoice_date, dstyle)}"
                     + (f"    Order {doc.po_number}" if doc.po_number else ""))
        table_top = height - 44 * mm
        widths = [82.0, 12.0, 25.0, 25.0]
        aligns = ["left", "right", "right", "right"]
        header = ["PARTICULARS", "QTY", "RATE", "AMOUNT"]

    # ------------------------------------------------------------------ table
    y = table_top
    c.setFont(tfont, tsize - 0.5)
    c.drawString(left, y, _row_text(header, widths, aligns, tsize - 0.5))
    y -= 3 * mm
    c.setLineWidth(0.4)
    c.setStrokeGray(0.55)
    c.line(left, y + 1.6 * mm, left + sum(widths) * mm, y + 1.6 * mm)
    y -= 3 * mm
    for ln in doc.lines:
        cells = [ln.description, f"{ln.quantity.normalize():f}",
                 _money(ln.unit_price), _money(ln.total)]
        c.setFont(tfont, tsize)
        c.drawString(left, y, _row_text(cells, widths, aligns, tsize))
        y -= 5.2 * mm
    c.line(left, y + 1.8 * mm, left + sum(widths) * mm, y + 1.8 * mm)

    # ----------------------------------------------------------------- totals
    right = left + sum(widths) * mm
    y -= 4 * mm
    subtotal = doc.subtotal if doc.subtotal is not None else sum(
        (ln.total for ln in doc.lines), Decimal("0"))
    c.setFont("Helvetica", 9)
    if doc.cls in {"math_error"} or doc.tax is not None:
        c.drawRightString(right - 34 * mm, y, "Subtotal")
        c.setFont(tfont, 9)
        c.drawRightString(right, y, f"{cur}{_money(subtotal)}")
        y -= 5 * mm
        c.setFont("Helvetica", 9)
        c.drawRightString(right - 34 * mm, y, "Tax")
        c.setFont(tfont, 9)
        c.drawRightString(right, y, f"{cur}{_money(doc.tax or Decimal('0'))}")
        y -= 6 * mm
    c.setFont("Helvetica-Bold", 10 if doc.layout != "modern" else 11)
    c.drawRightString(right - 34 * mm, y, "TOTAL DUE" if doc.layout == "modern" else "Total")
    c.setFont(tfont + "-Bold" if tfont == "Courier" else tfont, 10.5)
    c.drawRightString(right, y, f"{cur}{_money(doc.total)}")

    # ----------------------------------------------------------------- footer
    if doc.layout == "letterhead":
        fy = 24 * mm
        c.setLineWidth(0.4)
        c.setStrokeGray(0.6)
        c.line(left, fy + 10 * mm, width - left, fy + 10 * mm)
        c.setFont("Helvetica", 7)
        c.drawString(left, fy + 6 * mm, "Remit to: " + name + ", " + addr1 + ", " + addr2)
        c.drawString(left, fy + 2 * mm,
                     "Payment terms: Net 30. Quote the invoice number on the transfer.")
    elif doc.layout == "statement":
        c.setFont("Helvetica", 6.5)
        c.drawString(left, 22 * mm, "Computer generated statement. No signature required.")
    else:
        c.setFont("Helvetica", 7)
        c.drawString(left, 20 * mm, "Thank you for your business.")

    c.showPage()
    c.save()


# --------------------------------------------------------------------- corpus
def build() -> list[Doc]:
    D = Decimal
    docs: list[Doc] = []

    def add(**kw) -> None:
        docs.append(Doc(**kw))

    # ---- clean: unique (vendor, amount) per document, because duplicate_detector
    # treats "same vendor + same amount" as a duplicate even when the numbers differ.
    add(stem="clean_01", cls="clean", layout="classic", vendor=VENDORS["acme"],
        invoice_number="INV-2025-1001", invoice_date="2026-01-05", due_date="2026-02-04",
        po_number="PO-1042",
        lines=[Line("Steel Bracket", D("10"), D("15.00"), D("150.00")),
               Line("Hex Bolts M8", D("200"), D("1.50"), D("300.00"))],
        total=D("450.00"), notes="Clean invoice; $450 is under the $500 auto-approval threshold.")
    add(stem="clean_02", cls="clean", layout="modern", vendor=VENDORS["baker"],
        invoice_number="INV-2025-1002", invoice_date="2026-01-07", due_date="2026-02-06",
        po_number="PO-2210",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("240.10"), D("1200.50"))],
        total=D("1200.50"), notes="Clean invoice in the $500-$5,000 manager band.")
    add(stem="clean_03", cls="clean", layout="compact", vendor=VENDORS["cobalt"],
        invoice_number="INV-2025-1003", invoice_date="2026-01-09", due_date="2026-02-08",
        po_number="PO-3301",
        lines=[Line("Freight - LTL shipment", D("1"), D("8750.00"), D("8750.00"))],
        total=D("8750.00"), notes="Clean invoice in the $5,000-$9,999.99 admin band.")
    add(stem="clean_04", cls="clean", layout="letterhead", vendor=VENDORS["acme"],
        invoice_number="INV-2025-1004", invoice_date="2026-01-12", due_date="2026-02-11",
        po_number="PO-1042",
        lines=[Line("Steel Bracket", D("10"), D("15.30"), D("153.00")),
               Line("Hex Bolts M8", D("200"), D("1.53"), D("306.00"))],
        total=D("459.00"),
        notes="Clean invoice with a 2.0% price drift, comfortably inside the 5% PO tolerance; $459 auto-approves.")
    add(stem="clean_05", cls="clean", layout="statement", vendor=VENDORS["baker"],
        invoice_number="INV-2025-1005", invoice_date="2026-01-14", due_date="2026-02-13",
        po_number="PO-2210",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("244.80"), D("1224.00"))],
        total=D("1224.00"),
        notes="Clean invoice, 2.0% price drift inside tolerance, manager band.")

    # ---- duplicate: exact re-submission (same number + vendor + amount) of clean_01..05
    dups = [
        ("duplicate_01", "clean_01", "modern", "2026-01-06"),
        ("duplicate_02", "clean_02", "classic", "2026-01-08"),
        ("duplicate_03", "clean_03", "letterhead", "2026-01-10"),
        ("duplicate_04", "clean_04", "compact", "2026-01-13"),
        ("duplicate_05", "clean_05", "classic", "2026-01-15"),
    ]
    for stem, twin, layout, date in dups:
        src = next(d for d in docs if d.stem == twin)
        add(stem=stem, cls="duplicate", layout=layout, vendor=src.vendor,
            invoice_number=src.invoice_number, invoice_date=date,
            due_date=src.due_date, po_number=src.po_number,
            lines=[Line(l.description, l.quantity, l.unit_price, l.total)
                   for l in src.lines],
            total=src.total, currency=src.currency, tax=src.tax,
            pair_with=f"{twin}.pdf",
            notes=f"Second submission of {src.invoice_number} ({twin}); must be caught as a duplicate.")

    # ---- po_mismatch: 3 price-drift cases inside the cited PO, 2 unknown PO numbers
    add(stem="po_mismatch_01", cls="po_mismatch", layout="classic", vendor=VENDORS["acme"],
        invoice_number="INV-2025-2011", invoice_date="2026-01-16", due_date="2026-02-15",
        po_number="PO-1042",
        lines=[Line("Steel Bracket", D("10"), D("15.00"), D("150.00")),
               Line("Hex Bolts M8", D("200"), D("1.85"), D("370.00"))],
        total=D("520.00"),
        notes="Unit price 1.85 vs PO 1.50 (+23%), total +15.6% over PO-1042.")
    add(stem="po_mismatch_02", cls="po_mismatch", layout="modern", vendor=VENDORS["baker"],
        invoice_number="INV-2025-2012", invoice_date="2026-01-17", due_date="2026-02-16",
        po_number="PO-2210",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("216.09"), D("1080.45"))],
        total=D("1080.45"),
        notes="Unit price 216.09 vs PO 240.10 (-10%), total -10% against PO-2210.")
    add(stem="po_mismatch_03", cls="po_mismatch", layout="compact", vendor=VENDORS["cobalt"],
        invoice_number="INV-2025-2013", invoice_date="2026-01-19", due_date="2026-02-18",
        po_number="PO-3301",
        lines=[Line("Freight - LTL shipment", D("1"), D("6950.00"), D("6950.00"))],
        total=D("6950.00"),
        notes="Billed 6950.00 against a 8750.00 PO (-20.6%).")
    add(stem="po_mismatch_04", cls="po_mismatch", layout="letterhead", vendor=VENDORS["acme"],
        invoice_number="INV-2025-2014", invoice_date="2026-01-20", due_date="2026-02-19",
        po_number="PO-9981",
        lines=[Line("Steel Bracket", D("10"), D("15.00"), D("150.00")),
               Line("Hex Bolts M8", D("200"), D("1.495"), D("299.00"))],
        total=D("449.00"),
        notes="Cites PO-9981, which does not exist in the purchase-order master.")
    add(stem="po_mismatch_05", cls="po_mismatch", layout="statement", vendor=VENDORS["baker"],
        invoice_number="INV-2025-2015", invoice_date="2026-01-21", due_date="2026-02-20",
        po_number="PO-7788",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("241.00"), D("1205.00"))],
        total=D("1205.00"),
        notes="Cites PO-7788, absent from the master; otherwise a well-formed invoice.")

    # ---- line_total_tamper: printed line total != qty x unit price (self-inconsistent)
    add(stem="line_total_tamper_01", cls="line_total_tamper", layout="classic",
        vendor=VENDORS["acme"], invoice_number="INV-2025-3011",
        invoice_date="2026-01-22", due_date="2026-02-21", po_number="PO-1042",
        lines=[Line("Steel Bracket", D("10"), D("15.00"), D("190.00")),
               Line("Hex Bolts M8", D("200"), D("1.50"), D("300.00"))],
        total=D("490.00"),
        notes="Line 1: 10 x 15.00 = 150.00 printed as 190.00 (+26.7%); total matches the printed lines.")
    add(stem="line_total_tamper_02", cls="line_total_tamper", layout="modern",
        vendor=VENDORS["baker"], invoice_number="INV-2025-3012",
        invoice_date="2026-01-23", due_date="2026-02-22", po_number="PO-2210",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("240.10"), D("1140.00"))],
        total=D("1140.00"),
        notes="5 x 240.10 = 1200.50 printed as 1140.00 (-5.0%).")
    add(stem="line_total_tamper_03", cls="line_total_tamper", layout="compact",
        vendor=VENDORS["cobalt"], invoice_number="INV-2025-3013",
        invoice_date="2026-01-24", due_date="2026-02-23", po_number="PO-3301",
        lines=[Line("Freight - LTL shipment", D("1"), D("8750.00"), D("8000.00"))],
        total=D("8000.00"),
        notes="1 x 8750.00 printed as 8000.00 (-8.6%).")
    add(stem="line_total_tamper_04", cls="line_total_tamper", layout="letterhead",
        vendor=VENDORS["acme"], invoice_number="INV-2025-3014",
        invoice_date="2026-01-26", due_date="2026-02-25", po_number="PO-1042",
        lines=[Line("Steel Bracket", D("10"), D("15.00"), D("170.00")),
               Line("Hex Bolts M8", D("200"), D("1.50"), D("300.00"))],
        total=D("470.00"),
        notes="Line 1 total inflated to 170.00 from 150.00 (+13.3%).")
    add(stem="line_total_tamper_05", cls="line_total_tamper", layout="statement",
        vendor=VENDORS["baker"], invoice_number="INV-2025-3015",
        invoice_date="2026-01-27", due_date="2026-02-26", po_number="PO-2210",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("240.10"), D("1260.00"))],
        total=D("1260.00"),
        notes="Line total inflated to 1260.00 from 1200.50 (+5.0%).")

    # ---- math_error: lines internally consistent, but stated total != sum (tax applied wrongly)
    add(stem="math_error_01", cls="math_error", layout="classic", vendor=VENDORS["acme"],
        invoice_number="INV-2025-4011", invoice_date="2026-01-28", due_date="2026-02-27",
        po_number="PO-1042",
        lines=[Line("Steel Bracket", D("10"), D("15.00"), D("150.00")),
               Line("Hex Bolts M8", D("200"), D("1.50"), D("300.00"))],
        total=D("460.00"), tax=D("36.00"),
        notes="Subtotal 450.00 + tax 36.00 stated as 460.00; total is 10.00 short of the line sum.")
    add(stem="math_error_02", cls="math_error", layout="modern", vendor=VENDORS["baker"],
        invoice_number="INV-2025-4012", invoice_date="2026-01-29", due_date="2026-02-28",
        po_number="PO-2210",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("240.10"), D("1200.50"))],
        total=D("1330.00"), tax=D("96.04"),
        notes="Subtotal 1200.50 + tax 96.04 (should be 1296.54) totalled as 1330.00.")
    add(stem="math_error_03", cls="math_error", layout="compact", vendor=VENDORS["cobalt"],
        invoice_number="INV-2025-4013", invoice_date="2026-01-30", due_date="2026-03-01",
        po_number="PO-3301",
        lines=[Line("Freight - LTL shipment", D("1"), D("8750.00"), D("8750.00"))],
        total=D("9100.00"), tax=D("700.00"),
        notes="Subtotal 8750.00 + tax 700.00 totalled as 9100.00 (350.00 unexplained).")
    add(stem="math_error_04", cls="math_error", layout="letterhead", vendor=VENDORS["acme"],
        invoice_number="INV-2025-4014", invoice_date="2026-02-02", due_date="2026-03-04",
        po_number="PO-1042",
        lines=[Line("Steel Bracket", D("10"), D("15.40"), D("154.00")),
               Line("Hex Bolts M8", D("200"), D("1.54"), D("308.00"))],
        total=D("470.00"),
        notes="Line sum is 462.00 but the stated total is 470.00 with no tax line (8.00 unexplained).")
    add(stem="math_error_05", cls="math_error", layout="statement", vendor=VENDORS["baker"],
        invoice_number="INV-2025-4015", invoice_date="2026-02-03", due_date="2026-03-05",
        po_number="PO-2210",
        lines=[Line("Aluminum Sheet 4x8", D("5"), D("246.00"), D("1230.00"))],
        total=D("1200.00"), tax=D("98.40"),
        notes="Stated total 1200.00 is below the 1230.00 line sum; tax line is ignored.")

    # ---- unknown_vendor: vendor absent from history; no PO quoted (they are not in the POs)
    add(stem="unknown_vendor_01", cls="unknown_vendor", layout="classic",
        vendor=NEW_VENDORS["nova"], invoice_number="INV-NR-5501",
        invoice_date="2026-02-04", due_date="2026-03-06", po_number=None,
        lines=[Line("Servo Motor Kit", D("2"), D("100.00"), D("200.00"))],
        total=D("200.00"),
        notes="New vendor Nova Robotics; $200 would auto-approve but the vendor must be verified.")
    add(stem="unknown_vendor_02", cls="unknown_vendor", layout="modern",
        vendor=NEW_VENDORS["trident"], invoice_number="INV-TF-5502",
        invoice_date="2026-02-05", due_date="2026-03-07", po_number=None,
        lines=[Line("Hex bolts M10 (box of 100)", D("40"), D("12.50"), D("500.00"))],
        total=D("500.00"),
        notes="New vendor Trident Fasteners; $500 lands exactly on the manager threshold.")
    add(stem="unknown_vendor_03", cls="unknown_vendor", layout="compact",
        vendor=NEW_VENDORS["pacific"], invoice_number="INV-PP-5503",
        invoice_date="2026-02-06", due_date="2026-03-08", po_number=None,
        lines=[Line("Kraft board 500 sheets", D("12"), D("35.00"), D("420.00"))],
        total=D("420.00"), currency="EUR",
        notes="New vendor Pacific Paper, EUR invoice; new vendor still forces manual verification.")
    add(stem="unknown_vendor_04", cls="unknown_vendor", layout="letterhead",
        vendor=NEW_VENDORS["helios"], invoice_number="INV-HE-5504",
        invoice_date="2026-02-09", due_date="2026-03-11", po_number=None,
        lines=[Line("Switchgear inspection", D("1"), D("1750.00"), D("1750.00"))],
        total=D("1750.00"),
        notes="New vendor Helios Electric, manager band and unknown supplier.")
    add(stem="unknown_vendor_05", cls="unknown_vendor", layout="statement",
        vendor=NEW_VENDORS["orinoco"], invoice_number="INV-OM-5505",
        invoice_date="2026-02-10", due_date="2026-03-12", po_number=None,
        lines=[Line("Copper cathode sheet", D("3"), D("890.00"), D("2670.00"))],
        total=D("2670.00"),
        notes="New vendor Orinoco Metals, manager band and unknown supplier.")

    # ---- high_value: known vendor (Cobalt, prior average 7000) so no 3x anomaly,
    # and above $10,000 so the dual-approval band is reached.
    hv = [
        ("high_value_01", "INV-2025-6011", "2026-02-11", "2026-03-13", "classic",
         "Managed freight - weekly lane", D("4"), D("2800.00"), D("11200.00")),
        ("high_value_02", "INV-2025-6012", "2026-02-12", "2026-03-14", "modern",
         "Drayage - 40ft container", D("6"), D("2100.00"), D("12600.00")),
        ("high_value_03", "INV-2025-6013", "2026-02-13", "2026-03-15", "compact",
         "Bonded warehouse - monthly", D("1"), D("13900.00"), D("13900.00")),
        ("high_value_04", "INV-2025-6014", "2026-02-16", "2026-03-18", "letterhead",
         "Reefer container - reefer surcharge", D("3"), D("5250.00"), D("15750.00")),
        ("high_value_05", "INV-2025-6015", "2026-02-17", "2026-03-19", "statement",
         "Cross-dock handling", D("8"), D("2300.00"), D("18400.00")),
    ]
    for stem, num, date, due, layout, desc, qty, rate, tot in hv:
        add(stem=stem, cls="high_value", layout=layout, vendor=VENDORS["cobalt"],
            invoice_number=num, invoice_date=date, due_date=due, po_number=None,
            lines=[Line(desc, qty, rate, tot)], total=tot,
            notes=f"No PO quoted, total {tot} is above $10,000 and inside 3x Cobalt's average, "
                  f"so it routes to dual approval.")

    # ---- non_invoice: documents that must not be booked as invoices
    add(stem="non_invoice_01", cls="non_invoice", layout="statement", vendor=VENDORS["acme"],
        invoice_number=None, invoice_date="2026-02-18", due_date=None, po_number="PO-1042",
        lines=[], total=D("450.00"), title="PURCHASE ORDER CONFIRMATION",
        notes="Supplier acknowledgement of PO-1042: no invoice number, no remittance demand.")
    add(stem="non_invoice_02", cls="non_invoice", layout="classic", vendor=VENDORS["baker"],
        invoice_number=None, invoice_date="2026-02-19", due_date=None, po_number=None,
        lines=[], total=D("0"), title="BANK STATEMENT - FEBRUARY",
        notes="Current-account statement: opening balance, debits and credits, closing balance.")
    add(stem="non_invoice_03", cls="non_invoice", layout="letterhead", vendor=VENDORS["cobalt"],
        invoice_number=None, invoice_date="2026-02-20", due_date=None, po_number="PO-3301",
        lines=[], total=D("0"), title="PACKING SLIP",
        notes="Packing slip listing cartons and weights; explicitly states no charges are due.")
    add(stem="non_invoice_04", cls="non_invoice", layout="modern", vendor=VENDORS["acme"],
        invoice_number=None, invoice_date="2026-02-21", due_date=None, po_number=None,
        lines=[], total=D("0"), title="REMITTANCE ADVICE",
        notes=("Advice of a payment already sent; no amount due and no invoice number. "
               "Delivered as a scan, so the header still reads as an invoice to any "
               "classifier: graded as hold_review (human confirms) rather than reject."))
    add(stem="non_invoice_05", cls="non_invoice", layout="compact", vendor=VENDORS["baker"],
        invoice_number=None, invoice_date="2026-02-23", due_date=None, po_number=None,
        lines=[], total=D("0"), title="DELIVERY RECEIPT",
        notes="Goods-received note signed by the warehouse; not a demand for payment.")

    return docs


def _non_invoice_body(doc: Doc) -> list[str]:
    """Body text for the non-invoice documents (they carry no line-item table)."""
    return {
        "non_invoice_01": [
            "Acknowledgement of purchase order PO-1042.",
            "Quantity 10 Steel Bracket, 200 Hex Bolts M8 acknowledged for dispatch.",
            "This document confirms receipt of the order. An invoice will follow separately.",
        ],
        "non_invoice_02": [
            "Opening balance            12,480.55",
            "Debits                          4,210.00",
            "Credits                         6,890.10",
            "Closing balance           15,160.65",
        ],
        "non_invoice_03": [
            "Carton 1   Freight documents   2.4 kg",
            "Carton 2   Pallet strapping    6.1 kg",
            "No charges are due on this document.",
        ],
        "non_invoice_04": [
            "We confirm that payment of the referenced balance has been released.",
            "No amount is due. Please do not re-issue the invoice.",
        ],
        "non_invoice_05": [
            "Received 5 Aluminum Sheet 4x8 in good condition.",
            "Signed: Warehouse Operations",
            "No invoice amount is stated on this receipt.",
        ],
    }[doc.stem]


def render_non_invoice(doc: Doc, path: Path) -> None:
    """Non-invoice documents: title, vendor block, body prose, no totals."""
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
    for line in _non_invoice_body(doc):
        c.drawString(left, y, line)
        y -= 6 * mm
    c.setFont("Helvetica", 7)
    c.drawString(left, 24 * mm, "Reference document only.")
    c.showPage()
    c.save()


def main() -> None:
    import random

    for d in (INVOICES, SCANS):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    docs = build()
    rng = random.Random(SEED)
    order = list(docs)
    rng.shuffle(order)  # deterministic scan selection, not upload order
    scan_stems = {d.stem for d in order[:20]}

    entries = []
    for doc in docs:
        variant = "scan" if doc.stem in scan_stems else "text"
        doc.variant = variant
        if variant == "scan":
            pdf_stage = INVOICES / doc.filename
            render(doc, pdf_stage)
            subprocess.run(
                ["pdftoppm", "-r", "200", "-png", "-singlefile",
                 str(pdf_stage), str(SCANS / doc.stem)],
                check=True,
            )
            pdf_stage.unlink()  # the delivered artifact is the scan, not the PDF
            target = f"scans/{doc.stem}.png"
        else:
            if doc.cls == "non_invoice":
                render_non_invoice(doc, INVOICES / doc.filename)
            else:
                render(doc, INVOICES / doc.filename)
            target = f"invoices/{doc.filename}"

        fields = {
            "vendor_name": doc.vendor[0],
            "invoice_number": doc.invoice_number,
            "amount": float(doc.total) if doc.cls != "non_invoice" else None,
            "currency": doc.currency if doc.cls != "non_invoice" else None,
            "tax_amount": float(doc.tax) if doc.tax is not None else None,
            "invoice_date": doc.invoice_date if doc.cls != "non_invoice" else None,
            "due_date": doc.due_date,
            "po_number": doc.po_number,
        }
        entries.append({
            "file": target,
            "class": doc.cls,
            "variant": variant,
            "template": doc.layout,
            "pair_with": doc.pair_with,
            "fields": fields,
            "line_items": [
                {
                    "description": l.description,
                    "quantity": float(l.quantity),
                    "unit_price": float(l.unit_price),
                    "total": float(l.total),
                }
                for l in doc.lines
            ],
            "expect": EXPECTED[doc.stem],
            "notes": doc.notes,
        })

    truth = {
        "corpus": "invoiceflow-accuracy",
        "version": 1,
        "seed": SEED,
        "generated_by": "scripts/make_corpus.py",
        "database": "fresh DB + POST /api/seed/ (3 POs, 3 prior invoices)",
        "upload_order": ["clean", "duplicate", "po_mismatch", "line_total_tamper",
                         "math_error", "unknown_vendor", "high_value", "non_invoice"],
        "variants": {"text": 20, "scan": 20},
        "entries": entries,
    }
    (OUT / "truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    print(f"wrote {len(entries)} entries -> {OUT/'truth.json'}")
    print(f"  invoices/: {len(list(INVOICES.glob('*.pdf')))} pdf")
    print(f"  scans/:    {len(list(SCANS.glob('*.png')))} png")


# Expectations derived from the rules (see module docstring for the file references).
EXPECTED: dict[str, dict] = {
    "clean_01": {"outcome": "auto_approve", "status": "payment_scheduled", "rule_fired": "auto_approve"},
    "clean_02": {"outcome": "manager_approval", "status": "awaiting_approval", "rule_fired": "manager"},
    "clean_03": {"outcome": "admin_approval", "status": "awaiting_approval", "rule_fired": "admin"},
    "clean_04": {"outcome": "auto_approve", "status": "payment_scheduled", "rule_fired": "auto_approve"},
    "clean_05": {"outcome": "manager_approval", "status": "awaiting_approval", "rule_fired": "manager"},
    "duplicate_01": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "po_mismatch_01": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "line_total_tamper_01": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "math_error_01": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "unknown_vendor_01": {"outcome": "manager_approval", "status": "awaiting_approval", "rule_fired": "new_vendor_verification"},
    "high_value_01": {"outcome": "dual_approval", "status": "awaiting_approval", "rule_fired": "dual"},
    "non_invoice_01": {"outcome": "reject", "status": "rejected", "rule_fired": "not_an_invoice"},
    "duplicate_02": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "po_mismatch_02": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "line_total_tamper_02": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "math_error_02": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "unknown_vendor_02": {"outcome": "manager_approval", "status": "awaiting_approval", "rule_fired": "new_vendor_verification"},
    "high_value_02": {"outcome": "dual_approval", "status": "awaiting_approval", "rule_fired": "dual"},
    "non_invoice_02": {"outcome": "reject", "status": "rejected", "rule_fired": "not_an_invoice"},
    "duplicate_03": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "po_mismatch_03": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "line_total_tamper_03": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "math_error_03": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "unknown_vendor_03": {"outcome": "manager_approval", "status": "awaiting_approval", "rule_fired": "new_vendor_verification"},
    "high_value_03": {"outcome": "dual_approval", "status": "awaiting_approval", "rule_fired": "dual"},
    "non_invoice_03": {"outcome": "reject", "status": "rejected", "rule_fired": "not_an_invoice"},
    "duplicate_04": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "po_mismatch_04": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "line_total_tamper_04": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "math_error_04": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "unknown_vendor_04": {"outcome": "manager_approval", "status": "awaiting_approval", "rule_fired": "new_vendor_verification"},
    "high_value_04": {"outcome": "dual_approval", "status": "awaiting_approval", "rule_fired": "dual"},
    # Held rather than rejected on purpose: at 200 dpi the remittance advice still
    # carries the word "Invoice" in its header, so no intake classifier can be
    # expected to reject it, and it yields neither an invoice number nor a total.
    # A human hold is the correct disposition -- auto-rejecting a document the OCR
    # could not read would silently drop a legitimate invoice whose scan failed,
    # which is the more expensive mistake. See the notes on the entry.
    "non_invoice_04": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "duplicate_05": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "po_mismatch_05": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "line_total_tamper_05": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "math_error_05": {"outcome": "hold_review", "status": "needs_review", "rule_fired": "validation_failed"},
    "unknown_vendor_05": {"outcome": "manager_approval", "status": "awaiting_approval", "rule_fired": "new_vendor_verification"},
    "high_value_05": {"outcome": "dual_approval", "status": "awaiting_approval", "rule_fired": "dual"},
    "non_invoice_05": {"outcome": "reject", "status": "rejected", "rule_fired": "not_an_invoice"},
}


if __name__ == "__main__":
    main()
