from decimal import Decimal

from app.core.orders.buy_again import one_tap_qty, requested_lines
from app.core.orders.placement import OrderItem


def order_item(
    product_id: str, qty: str, sort: int, substitute_for: str | None = None
) -> OrderItem:
    return OrderItem(
        id=f"i{sort}",
        store_id="s",
        order_id="o",
        product_id=product_id,
        name_uz=product_id,
        name_ru=product_id,
        unit="kg",
        step=Decimal("0.250"),
        is_weighed=True,
        requested_qty=Decimal(qty),
        unit_price=1000,
        line_total=1000,
        sort=sort,
        substitute_for=substitute_for,
    )


def test_reorder_uses_original_products_and_skips_substitute_lines():
    items = [
        order_item("olma", "1", 0, None),
        order_item("nok", "1", 1, substitute_for="i0"),
        order_item("anor", "2", 2),
    ]
    assert [(i.product_id, q) for i, q in requested_lines(items)] == [
        ("olma", Decimal("1")),
        ("anor", Decimal("2")),
    ]


def test_reorder_sums_repeated_lines_of_the_same_product_in_sort_order():
    items = [order_item("anor", "0.5", 3), order_item("olma", "1", 1), order_item("anor", "1", 2)]
    assert [(i.product_id, q) for i, q in requested_lines(items)] == [
        ("olma", Decimal("1")),
        ("anor", Decimal("1.5")),
    ]


def test_one_tap_qty_is_at_least_one_step_and_at_most_the_line_cap():
    cases = [
        ("0.1", "0.250", "100", "0.250"),
        ("1.3", "0.250", "100", "1.250"),
        ("5", "1", "2.5", "2"),
    ]
    for last, step, cap, expected in cases:
        assert one_tap_qty(Decimal(last), Decimal(step), Decimal(cap)) == Decimal(expected)
