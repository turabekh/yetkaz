from datetime import UTC, date, datetime

import pytest

from app.core.clock import FixedClock
from app.core.inventory.overview import StockSummary
from app.core.reports.dashboard import (
    DashboardRange,
    DashboardService,
    DurationTotals,
    InstoreTotals,
    OrderFigures,
    average_seconds,
    share_percent,
    window_for,
)


@pytest.mark.parametrize(
    ("count", "total", "expected"),
    [(0, 0, None), (1, 90, 90), (2, 3, 2), (3, 4, 1), (2, 1, 1), (4, 10, 3)],
)
def test_average_seconds_rounds_half_up_and_is_null_without_rows(count, total, expected):
    assert average_seconds(DurationTotals(count, total)) == expected


@pytest.mark.parametrize(
    ("part", "whole", "expected"),
    [
        (0, 0, None),
        (0, 5, 0),
        (1, 3, 33),
        (2, 3, 67),
        (1, 8, 13),
        (1, 200, 1),
        (1, 201, 0),
        (5, 5, 100),
    ],
)
def test_voice_share_is_whole_percent_half_up_and_null_without_orders(part, whole, expected):
    assert share_percent(part, whole) == expected


def test_today_is_the_tashkent_day_and_7d_includes_today():
    late_utc = datetime(2026, 1, 1, 20, 0, tzinfo=UTC)
    today = window_for(DashboardRange.TODAY, late_utc)
    assert (today.start, today.end) == (date(2026, 1, 2), date(2026, 1, 2))
    assert today.start_at == datetime(2026, 1, 1, 19, 0, tzinfo=UTC)
    assert today.end_at == datetime(2026, 1, 2, 19, 0, tzinfo=UTC)
    week = window_for(DashboardRange.WEEK, late_utc)
    assert (week.start, week.end) == (date(2025, 12, 27), date(2026, 1, 2))


class EmptyRepo:
    async def order_figures(self, store_id, low, high):
        return OrderFigures(0, 0, 0)

    async def pick_totals(self, store_id, low, high):
        return DurationTotals(0, 0)

    async def delivery_totals(self, store_id, low, high):
        return DurationTotals(0, 0)

    async def instore_totals(self, store_id, low, high):
        return InstoreTotals(0, 0, 1, 5000)


class Stock:
    async def summary(self, store_id):
        return StockSummary(3, 1, 1, 1, 0, 0)


async def test_empty_range_gives_null_averages_and_share_and_returns_reduce_instore_revenue():
    d = await DashboardService(EmptyRepo(), Stock(), FixedClock()).dashboard(
        "s", DashboardRange.TODAY
    )
    assert d.orders == 0
    assert d.voice_share is None
    assert d.avg_pick_seconds is None
    assert d.pick_count == 0
    assert d.avg_delivery_seconds is None
    assert d.delivery_count == 0
    assert d.revenue_instore == -5000
    assert d.revenue_total == -5000
    assert (d.stock.low, d.stock.out, d.stock.negative) == (1, 1, 1)
