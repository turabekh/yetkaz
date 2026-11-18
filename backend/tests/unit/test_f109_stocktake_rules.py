from decimal import Decimal

import pytest

from app.core.inventory.entities import StocktakeLine
from app.core.inventory.errors import StocktakeQtyInvalid
from app.core.inventory.stocktake import clean_qty, review_line, summarise, value_impact


def line(expected: str, counted: str | None, cost: int | None = 1000) -> StocktakeLine:
    return StocktakeLine(
        "l", "s", "t", "p", Decimal(expected), Decimal(counted) if counted else None, last_cost=cost
    )


@pytest.mark.parametrize(
    ("difference", "cost", "impact"),
    [
        ("1.000", 1000, 1000),
        ("-0.500", 1001, -501),
        ("0.0005", 1000, 1),
        ("0.250", None, None),
        ("0.000", 5000, 0),
    ],
)
def test_value_impact_is_difference_times_last_cost_rounded_half_up(difference, cost, impact):
    assert value_impact(Decimal(difference), cost) == impact


def test_difference_is_counted_minus_on_hand_at_count_and_ignores_later_movements():
    counted = line("10.000", "6.000")
    counted.on_hand_at_count = Decimal("7.000")
    reviewed = review_line(counted, Decimal("12.000"))
    assert reviewed.since_start == Decimal("2.000")
    assert reviewed.difference == Decimal("-1.000")
    assert reviewed.value_impact == -1000


def test_line_without_last_cost_has_no_value_impact_and_is_counted_in_summary():
    reviewed = review_line(line("1", "3", cost=None), Decimal("1"))
    assert (reviewed.difference, reviewed.value_impact) == (Decimal("2"), None)
    summary = summarise([reviewed, review_line(line("1", "2"), Decimal("1"))])
    assert (summary.lines_without_cost, summary.value_up) == (1, 1000)


def test_posted_line_reports_applied_difference_and_value():
    posted = line("10.000", "6.000")
    posted.applied_difference, posted.applied_value = Decimal("-2.000"), -2000
    reviewed = review_line(posted, Decimal("99.000"))
    assert (reviewed.difference, reviewed.value_impact) == (Decimal("-2.000"), -2000)


def test_difference_falls_back_to_expected_when_on_hand_at_count_is_missing():
    reviewed = review_line(line("10.000", "6.000"), Decimal("7.000"))
    assert reviewed.since_start == Decimal("-3.000")
    assert reviewed.difference == Decimal("-4.000")
    assert reviewed.value_impact == -4000


def test_uncounted_line_has_no_difference_or_value_impact():
    reviewed = review_line(line("4.000", None), Decimal("5.000"))
    assert (reviewed.difference, reviewed.value_impact) == (None, None)


def test_summary_counts_lines_and_splits_value_up_and_down():
    rows = [
        review_line(line("1", "3"), Decimal("1")),
        review_line(line("5", "4"), Decimal("5")),
        review_line(line("2", "2"), Decimal("2")),
        review_line(line("2", None), Decimal("2")),
    ]
    summary = summarise(rows)
    assert (summary.total_lines, summary.counted_lines, summary.uncounted_lines) == (4, 3, 1)
    assert (summary.changed_lines, summary.value_up, summary.value_down) == (2, 2000, -1000)
    assert summary.value_net == 1000


@pytest.mark.parametrize("bad", ["1.0001", "NaN", "Infinity", "abc", "1e12"])
def test_counted_quantity_must_have_three_places_and_be_finite(bad):
    with pytest.raises(StocktakeQtyInvalid):
        clean_qty(bad)


def test_zero_delta_is_refused_but_zero_count_is_allowed():
    assert clean_qty("0") == Decimal("0.000")
    with pytest.raises(StocktakeQtyInvalid):
        clean_qty("0", allow_zero=False)
