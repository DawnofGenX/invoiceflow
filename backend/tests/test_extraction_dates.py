"""Due-date recovery: derive only what the document itself supports.

The extractor must never invent a payment date. It may (a) take an explicit due
line the model missed, or (b) apply stated payment terms to the invoice date.
A document that states neither yields null.
"""
from datetime import date

from app.agents.extraction import (
    _explicit_due_date,
    _payment_term_days,
    _resolve_due_date,
)


def test_model_value_wins():
    got, source = _resolve_due_date(
        {"due_date": "2026-02-11", "invoice_date": "2026-01-12"},
        "Payment terms: Net 30.",
    )
    assert got == date(2026, 2, 11)
    assert source == "document"


def test_explicit_iso_due_line_recovered():
    got, source = _resolve_due_date(
        {"due_date": None, "invoice_date": "2026-01-12"},
        "Invoice Date: 2026-01-12   Due: 2026-02-11",
    )
    assert got == date(2026, 2, 11)
    assert source == "document_text"


def test_explicit_slash_due_line_with_unambiguous_day():
    got, source = _resolve_due_date(
        {"due_date": None, "invoice_date": "2026-01-05"},
        "Due 25/01/2026\nTOTAL DUE $1,200.50",
    )
    assert got == date(2026, 1, 25)
    assert source == "document_text"


def test_ambiguous_slash_date_is_not_guessed():
    # 02/06/2026 could be 2 June or 6 February: refuse rather than invent.
    assert _explicit_due_date("Due 02/06/2026") is None
    got, source = _resolve_due_date({"due_date": None}, "Due 02/06/2026")
    assert got is None and source is None


def test_word_month_due_line():
    got, _ = _resolve_due_date({"due_date": None}, "Payment due: 15 Mar 2026")
    assert got == date(2026, 3, 15)


def test_net_terms_applied_to_invoice_date():
    got, source = _resolve_due_date(
        {"due_date": None, "invoice_date": "2026-01-12"},
        "Payment terms: Net 30. Quote the invoice number on the transfer.",
    )
    assert got == date(2026, 2, 11)
    assert source == "terms_net_30"


def test_net_terms_use_invoice_date_from_text_when_model_missed_it():
    got, source = _resolve_due_date(
        {"due_date": None, "invoice_date": None},
        "Reference INV-2025-1005    Dated 14/01/2026\nPayment terms: Net 45",
    )
    assert got == date(2026, 2, 28)
    assert source == "terms_net_45"


def test_silent_document_stays_null():
    # The statement layout prints neither a due date nor terms.
    text = "Reference INV-2025-1005    Dated 14/01/2026    Order PO-2210\nTotal $1,224.00"
    got, source = _resolve_due_date({"due_date": None, "invoice_date": "2026-01-14"}, text)
    assert got is None
    assert source is None


def test_terms_without_any_invoice_date_stays_null():
    got, source = _resolve_due_date({"due_date": None}, "Payment terms: Net 30")
    assert got is None and source is None


def test_payment_term_days_reads_only_net_terms():
    assert _payment_term_days("Payment terms: Net 30.") == 30
    assert _payment_term_days("Net 15 / NET 60") == 15
    assert _payment_term_days("network access plan") is None
