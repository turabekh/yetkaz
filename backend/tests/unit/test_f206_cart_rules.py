from decimal import Decimal

import pytest

from app.core.orders.cart import capped_sum, check_qty, hash_guest_token, line_total
from app.core.orders.errors import CartQtyStep, CartQtyTooLarge

D = Decimal
MAX = D("100")


@pytest.mark.parametrize(
    ("qty", "step", "error"),
    [
        (D("1"), D("1"), None),
        (D("0.5"), D("0.25"), None),
        (D("0.75"), D("0.25"), None),
        (D("1.5"), D("1"), CartQtyStep),
        (D("0.3"), D("0.25"), CartQtyStep),
        (D("0.0001"), D("0.001"), CartQtyStep),
        (D("-1"), D("1"), CartQtyStep),
        (D("0"), D("1"), CartQtyStep),
        (D("NaN"), D("1"), CartQtyStep),
        (D("101"), D("1"), CartQtyTooLarge),
        (D("100"), D("1"), None),
    ],
)
def test_cart_quantity_respects_product_step_and_line_limit(qty, step, error):
    if error is None:
        check_qty(qty, step, MAX)
    else:
        with pytest.raises(error):
            check_qty(qty, step, MAX)


@pytest.mark.parametrize(
    ("current", "added", "step", "expected"),
    [
        (D("2"), D("3"), D("1"), D("5")),
        (D("90"), D("20"), D("1"), D("100")),
        (D("99.5"), D("0.75"), D("0.75"), D("99.75")),
        (D("0"), D("0.5"), D("0.25"), D("0.5")),
        (D("0"), D("0.75"), D("0.5"), D("0.5")),
        (D("0"), D("0.25"), D("1"), D("0")),
        (D("1.3"), D("0.4"), D("0.5"), D("1.5")),
    ],
)
def test_merge_sums_and_caps_at_a_step_aligned_maximum(current, added, step, expected):
    assert capped_sum(current, added, step, MAX) == expected


@pytest.mark.parametrize(
    ("price", "qty", "total"),
    [(12000, D("0.5"), 6000), (999, D("0.5"), 500), (1001, D("0.25"), 250), (5, D("1.3"), 7)],
)
def test_line_total_rounds_half_up_to_whole_som(price, qty, total):
    assert line_total(price, qty) == total


def test_guest_token_is_stored_as_sha256_hex():
    assert len(hash_guest_token("abc")) == 64
    assert hash_guest_token("abc") != "abc"
