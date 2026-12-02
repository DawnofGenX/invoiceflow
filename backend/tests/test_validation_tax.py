"""Total arithmetic: the printed total must reconcile with lines AND stated tax.

A document that names a tax amount as an addition but prints a total equal to the
untaxed sum contradicts itself. Before this check existed, a scan whose subtotal
($450.00) and tax ($22.50) summed to $472.50 while its total said $450.00 was
auto-approved in full confidence: each line agreed with itself and the total
agreed with the lines, so the tax was compared against nothing.
"""
from decimal import Decimal

import pytest

from app.agents.validation import _TAX_INCLUSIVE, _tax_arithmetic, _tax_reasoning

D = Decimal


@pytest.mark.parametrize(
    "line_sum,total,tax,expect_ok,expect_shape",
    [
        # no tax stated: total must equal the line items
        (D("450.00"), D("450.00"), D("0"), True, "untaxed"),
        (D("450.00"), D("450.50"), D("0"), False, "untaxed"),
        # tax stated and added: total must equal lines + tax
        (D("450.00"), D("472.50"), D("22.50"), True, "tax_added"),
        (D("1200.50"), D("1296.54"), D("96.04"), True, "tax_added"),
        # tax stated but not added: the defect this check exists to catch
        (D("450.00"), D("450.00"), D("22.50"), False, "tax_not_applied"),
        (D("1230.00"), D("1200.00"), D("98.40"), False, "neither"),
        # rounding head-room is one cent, not one percent
        (D("450.00"), D("472.51"), D("22.50"), True, "tax_added"),
        (D("450.00"), D("450.52"), D("22.50"), False, "neither"),
    ],
)
def test_shapes(line_sum, total, tax, expect_ok, expect_shape):
    got = _tax_arithmetic(line_sum, total, tax)
    assert got["ok"] is expect_ok
    assert got["shape"] == expect_shape


def test_tax_inclusive_phrase_rescues_the_untaxed_shape():
    got = _tax_arithmetic(D("450.00"), D("450.00"), D("22.50"), inclusive=True)
    assert got["ok"] is True
    assert got["shape"] == "tax_inclusive"


def test_expected_total_is_lines_plus_tax_when_mismatched():
    got = _tax_arithmetic(D("450.00"), D("450.00"), D("22.50"))
    assert got["expected"] == D("472.50")
    assert got["diff"] == D("22.50")


@pytest.mark.parametrize(
    "text",
    [
        "Total (tax inclusive): $472.50",
        "All prices include GST.",
        "Prices are inclusive of VAT.",
        "Amounts shown inclusive of HST",
        "HST-inclusive pricing",
    ],
)
def test_inclusive_phrasing_is_recognised(text):
    assert _TAX_INCLUSIVE.search(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "Subtotal $450.00\nTax (8%): $22.50\nTotal: $450.00",
        "Tax: 22.50",
        "No tax applies to this shipment.",
        "Delivery is included in the freight charge.",
    ],
)
def test_non_inclusive_phrasing_is_not_matched(text):
    assert _TAX_INCLUSIVE.search(text) is None


def test_reasoning_names_the_unapplied_tax():
    got = _tax_reasoning(D("450.00"), D("450.00"), D("22.50"), "tax_not_applied")
    assert "does not add it" in got
    assert "472.50" in got


def test_reasoning_says_match_when_tax_added():
    got = _tax_reasoning(D("450.00"), D("472.50"), D("22.50"), "tax_added")
    assert "(match)" in got
