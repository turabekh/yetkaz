import pytest

from app.core.orders.errors import OrderBelowMinimum, OrderTotalChanged
from app.core.orders.placement import check_totals, clean_note, payment_methods


@pytest.mark.parametrize(
    ("subtotal", "fee", "minimum", "expected", "total"),
    [
        (12000, 8000, 0, None, 20000),
        (50000, 0, 50000, 50000, 50000),
        (60000, 8000, 50000, 68000, 68000),
    ],
)
def test_total_is_subtotal_plus_fee_when_rules_pass(subtotal, fee, minimum, expected, total):
    assert check_totals(subtotal, fee, minimum, expected) == total


def test_minimum_applies_to_subtotal_not_fee():
    with pytest.raises(OrderBelowMinimum) as error:
        check_totals(45000, 8000, 50000, None)
    assert error.value.fields == {"min_total": "50000"}


def test_changed_total_carries_new_totals():
    with pytest.raises(OrderTotalChanged) as error:
        check_totals(12000, 8000, 0, 12000)
    assert error.value.fields == {"subtotal": "12000", "delivery_fee": "8000", "total": "20000"}


def test_transfer_is_offered_only_when_a_card_is_set():
    assert payment_methods("") == ["cash"]
    assert payment_methods("   ") == ["cash"]
    assert payment_methods("8600 **** 1234 Ali") == ["cash", "transfer"]


def test_note_is_collapsed_and_blank_becomes_none():
    assert clean_note("  qo'ng'iroq   qiling ") == "qo'ng'iroq qiling"
    assert clean_note("   ") is None
    assert clean_note(None) is None
