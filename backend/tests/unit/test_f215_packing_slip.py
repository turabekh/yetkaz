from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.fulfilment.packing import amount_to_collect, slip_lines, valid_bag_count
from app.core.orders.placement import Order, OrderItem

AT = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)


def item(item_id, name, status, requested, picked=None, price=10000, substitute_for=None):
    qty = picked if picked is not None else Decimal(requested)
    total = 0 if status in ("out", "substituted") else price * qty
    return OrderItem(
        item_id,
        "s",
        "o",
        f"p-{item_id}",
        name,
        f"{name}-ru",
        "kg",
        Decimal("0.001"),
        True,
        Decimal(requested),
        price,
        int(total),
        1,
        status,
        Decimal(picked) if picked is not None else None,
        substitute_for=substitute_for,
    )


def order(method="cash", status="unpaid", total=68000):
    return Order(
        "o",
        "s",
        7,
        "c",
        "packed",
        "catalog",
        "call_me",
        method,
        status,
        {},
        None,
        None,
        60000,
        8000,
        total,
        None,
        "cl",
        AT,
    )


def test_slip_for_a_mixed_order_lists_final_qty_and_changes_out_substituted_and_weight():
    items = [
        item("a", "Olma", "picked", "2.000", Decimal("2.000")),
        item("b", "Kartoshka", "picked", "1.000", Decimal("1.150")),
        item("c", "Sut", "substituted", "1.000"),
        item("d", "Anor", "picked", "1.000", Decimal("1.000"), substitute_for="c"),
        item("e", "Non", "out", "3.000"),
    ]
    lines, changes = slip_lines(items)
    assert [(line.item.id, str(line.final_qty)) for line in lines] == [
        ("a", "2.000"),
        ("b", "1.150"),
        ("c", "0.000"),
        ("d", "1.000"),
        ("e", "0.000"),
    ]
    assert lines[3].substitute_for_name_uz == "Sut"
    assert lines[0].substitute_for_name_uz is None
    assert [(c.kind, c.name_uz, str(c.from_qty), str(c.to_qty)) for c in changes] == [
        ("weight", "Kartoshka", "1.000", "1.150"),
        ("substituted", "Sut", "1.000", "0.000"),
        ("out", "Non", "3.000", "0.000"),
    ]
    assert changes[1].substitute_name_uz == "Anor"
    assert changes[1].detail == "Anor"
    assert changes[0].detail == "1.000 → 1.150"


@pytest.mark.parametrize(
    ("method", "paid", "expected"),
    [
        ("cash", 0, 68000),
        ("cash", 68000, 0),
        ("transfer", 0, 68000),
        ("transfer", 60000, 8000),
        ("transfer", 68000, 0),
        ("transfer", 70000, 0),
    ],
)
def test_amount_to_collect_is_the_amount_due_for_cash_and_transfer(method, paid, expected):
    assert amount_to_collect(replace(order(method, "unpaid"), amount_paid=paid)) == expected


def test_amount_to_collect_follows_the_current_total_after_weights():
    assert amount_to_collect(replace(order(), total=71500)) == 71500


@pytest.mark.parametrize(
    ("value", "ok"), [(0, False), (1, True), (20, True), (21, False), (-1, False), (True, False)]
)
def test_bag_count_must_be_between_1_and_20(value, ok):
    assert valid_bag_count(value) is ok
