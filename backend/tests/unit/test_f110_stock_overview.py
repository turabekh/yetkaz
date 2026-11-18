from decimal import Decimal

import pytest

from app.core.inventory.errors import StockInvalidCursor
from app.core.inventory.overview import (
    MAX_CURSOR,
    DocumentKind,
    StockStatus,
    decode_history_cursor,
    decode_stock_cursor,
    document_ref,
    encode_stock_cursor,
    stock_status,
    stock_value,
)

D = Decimal
STATUS_CASES = [
    (D("-1"), D("0"), None, D("0"), StockStatus.NEGATIVE),
    (D("-0.001"), D("0"), D("5"), D("5"), StockStatus.NEGATIVE),
    (D("0"), D("0"), None, D("0"), StockStatus.OUT),
    (D("3"), D("3"), None, D("0"), StockStatus.OUT),
    (D("3"), D("4"), None, D("0"), StockStatus.OUT),
    (D("3"), D("1"), D("2"), D("0"), StockStatus.LOW),
    (D("3"), D("1"), D("1.999"), D("10"), StockStatus.IN),
    (D("5"), D("0"), None, D("5"), StockStatus.LOW),
    (D("5.001"), D("0"), None, D("5"), StockStatus.IN),
    (D("10"), D("0"), D("0"), D("50"), StockStatus.IN),
]


@pytest.mark.parametrize(
    ("on_hand", "reserved", "threshold", "low_default", "expected"), STATUS_CASES
)
def test_stock_status_negative_beats_out_beats_low_and_product_threshold_beats_default(
    on_hand, reserved, threshold, low_default, expected
):
    assert stock_status(on_hand, reserved, threshold, low_default) == expected


VALUE_CASES = [
    (D("2.500"), 1000, 2500),
    (D("0.333"), 1000, 333),
    (D("0.0005"), 1000, 1),
    (D("0"), 1000, 0),
    (D("-3"), 1000, None),
    (D("-0.001"), 1000, None),
    (D("5"), None, None),
    (D("-5"), None, None),
]


@pytest.mark.parametrize(("on_hand", "last_cost", "expected"), VALUE_CASES)
def test_stock_value_is_zero_at_zero_and_null_when_negative_or_without_cost(
    on_hand, last_cost, expected
):
    assert stock_value(on_hand, last_cost) == expected


REF_CASES = [
    ("receipt", "r1", 12, DocumentKind.RECEIPT, "Receipt #12", "/admin/receipts/r1"),
    (
        "receipt_reversal",
        "r2",
        13,
        DocumentKind.RECEIPT_REVERSAL,
        "Receipt reversal #13",
        "/admin/receipts/r2",
    ),
    ("writeoff", "w1", None, DocumentKind.WRITEOFF, "Write-off", None),
    ("adjustment", "a1", None, DocumentKind.ADJUSTMENT, "Adjustment", None),
    ("stocktake", "s1", 3, DocumentKind.STOCKTAKE, "Stocktake #3", "/admin/stocktakes/s1"),
    ("product_import", "i1", None, DocumentKind.PRODUCT_IMPORT, "CSV import", None),
    ("order", "o1", None, DocumentKind.OTHER, "order", None),
]


@pytest.mark.parametrize(("ref_type", "ref_id", "number", "kind", "label", "link"), REF_CASES)
def test_document_ref_gives_kind_label_and_admin_link_per_ref_type(
    ref_type, ref_id, number, kind, label, link
):
    ref = document_ref(ref_type, ref_id, number)
    assert (ref.kind, ref.id, ref.label, ref.link) == (kind, ref_id, label, link)
    assert (ref.number, ref.ref_type) == (number, ref_type)


def test_stock_cursor_round_trips_unicode_names():
    product_id = "0190a000-0000-7000-8000-000000000001"
    name = "O" + chr(0x02BB) + "rik «yangi»"
    assert decode_stock_cursor(encode_stock_cursor(name, product_id)) == (name, product_id)


@pytest.mark.parametrize(
    "bad", ["abc", "!!!", encode_stock_cursor("x", "not-a-uuid"), "W1td", "x" * 1201]
)
def test_bad_stock_cursor_is_rejected(bad):
    with pytest.raises(StockInvalidCursor):
        decode_stock_cursor(bad)


@pytest.mark.parametrize("bad", ["0", "-1", "1.5", "abc", "٣", str(2**53), "9" * 17])
def test_bad_history_cursor_is_rejected(bad):
    with pytest.raises(StockInvalidCursor):
        decode_history_cursor(bad)


def test_history_cursor_accepts_a_positive_sequence():
    assert decode_history_cursor("42") == 42


def test_stock_cursor_for_a_200_character_cyrillic_name_fits_the_cap():
    product_id = "0190a000-0000-7000-8000-000000000001"
    name = ("Ж" + chr(0x2018)) * 100
    cursor = encode_stock_cursor(name, product_id)
    assert len(cursor) <= MAX_CURSOR
    assert decode_stock_cursor(cursor) == (name, product_id)
