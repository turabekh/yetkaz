from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Protocol

from app.core.clock import Clock
from app.core.inventory.overview import StockSummary
from app.core.orders.status import tashkent_range
from app.core.timezone import STORE_TIME_ZONE

DRILL_LIMIT = 500
WEEK_DAYS = 7


class DashboardRange(StrEnum):
    TODAY = "today"
    WEEK = "7d"


class DashboardMetric(StrEnum):
    PICK_TIME = "pick_time"
    DELIVERY_TIME = "delivery_time"
    INSTORE_SALES = "instore_sales"


@dataclass(frozen=True)
class DashboardWindow:
    range: DashboardRange
    start: date
    end: date
    start_at: datetime
    end_at: datetime


@dataclass(frozen=True)
class OrderFigures:
    orders: int
    voice_orders: int
    revenue_online: int


@dataclass(frozen=True)
class DurationTotals:
    count: int
    total_seconds: int


@dataclass(frozen=True)
class InstoreTotals:
    sales_count: int
    sales_total: int
    returns_count: int
    returns_total: int


@dataclass(frozen=True)
class DurationRow:
    order_id: str
    number: int
    start: datetime
    end: datetime
    seconds: int
    provider: str | None = None


@dataclass(frozen=True)
class InstoreRow:
    kind: str
    id: str
    number: int
    at: datetime
    amount: int
    cashier: str | None


@dataclass(frozen=True)
class Dashboard:
    window: DashboardWindow
    orders: int
    voice_orders: int
    voice_share: int | None
    revenue_online: int
    revenue_instore: int
    revenue_total: int
    avg_pick_seconds: int | None
    pick_count: int
    avg_delivery_seconds: int | None
    delivery_count: int
    stock: StockSummary


@dataclass(frozen=True)
class DurationDrill:
    window: DashboardWindow
    metric: DashboardMetric
    rows: list[DurationRow]
    count: int
    total_seconds: int
    avg_seconds: int | None


@dataclass(frozen=True)
class InstoreDrill:
    window: DashboardWindow
    rows: list[InstoreRow]
    totals: InstoreTotals
    revenue_instore: int


class DashboardRepo(Protocol):
    async def order_figures(self, store_id: str, low: datetime, high: datetime) -> OrderFigures: ...

    async def pick_totals(self, store_id: str, low: datetime, high: datetime) -> DurationTotals: ...

    async def delivery_totals(
        self, store_id: str, low: datetime, high: datetime
    ) -> DurationTotals: ...

    async def instore_totals(
        self, store_id: str, low: datetime, high: datetime
    ) -> InstoreTotals: ...

    async def pick_rows(
        self, store_id: str, low: datetime, high: datetime, limit: int
    ) -> list[DurationRow]: ...

    async def delivery_rows(
        self, store_id: str, low: datetime, high: datetime, limit: int
    ) -> list[DurationRow]: ...

    async def instore_rows(
        self, store_id: str, low: datetime, high: datetime, limit: int
    ) -> list[InstoreRow]: ...


class StockCounter(Protocol):
    async def summary(self, store_id: str) -> StockSummary: ...


def half_up_div(numerator: int, denominator: int) -> int:
    return (2 * numerator + denominator) // (2 * denominator)


def average_seconds(totals: DurationTotals) -> int | None:
    if totals.count <= 0:
        return None
    return half_up_div(totals.total_seconds, totals.count)


def share_percent(part: int, whole: int) -> int | None:
    if whole <= 0:
        return None
    return half_up_div(100 * part, whole)


def instore_revenue(totals: InstoreTotals) -> int:
    return totals.sales_total - totals.returns_total


def window_for(range_: DashboardRange, now: datetime) -> DashboardWindow:
    end = now.astimezone(STORE_TIME_ZONE).date()
    start = end if range_ is DashboardRange.TODAY else end - timedelta(days=WEEK_DAYS - 1)
    low, high = tashkent_range(start, end)
    if low is None or high is None:
        raise ValueError(range_)
    return DashboardWindow(range_, start, end, low, high)


@dataclass
class DashboardService:
    repo: DashboardRepo
    stock: StockCounter
    clock: Clock

    def window(self, range_: DashboardRange) -> DashboardWindow:
        return window_for(range_, self.clock.now())

    async def dashboard(self, store_id: str, range_: DashboardRange) -> Dashboard:
        w = self.window(range_)
        figures = await self.repo.order_figures(store_id, w.start_at, w.end_at)
        picks = await self.repo.pick_totals(store_id, w.start_at, w.end_at)
        deliveries = await self.repo.delivery_totals(store_id, w.start_at, w.end_at)
        instore = instore_revenue(await self.repo.instore_totals(store_id, w.start_at, w.end_at))
        return Dashboard(
            window=w,
            orders=figures.orders,
            voice_orders=figures.voice_orders,
            voice_share=share_percent(figures.voice_orders, figures.orders),
            revenue_online=figures.revenue_online,
            revenue_instore=instore,
            revenue_total=figures.revenue_online + instore,
            avg_pick_seconds=average_seconds(picks),
            pick_count=picks.count,
            avg_delivery_seconds=average_seconds(deliveries),
            delivery_count=deliveries.count,
            stock=await self.stock.summary(store_id),
        )

    async def durations(
        self, store_id: str, metric: DashboardMetric, range_: DashboardRange
    ) -> DurationDrill:
        w = self.window(range_)
        if metric is DashboardMetric.PICK_TIME:
            totals = await self.repo.pick_totals(store_id, w.start_at, w.end_at)
            rows = await self.repo.pick_rows(store_id, w.start_at, w.end_at, DRILL_LIMIT)
        else:
            totals = await self.repo.delivery_totals(store_id, w.start_at, w.end_at)
            rows = await self.repo.delivery_rows(store_id, w.start_at, w.end_at, DRILL_LIMIT)
        return DurationDrill(
            w, metric, rows, totals.count, totals.total_seconds, average_seconds(totals)
        )

    async def instore(self, store_id: str, range_: DashboardRange) -> InstoreDrill:
        w = self.window(range_)
        totals = await self.repo.instore_totals(store_id, w.start_at, w.end_at)
        rows = await self.repo.instore_rows(store_id, w.start_at, w.end_at, DRILL_LIMIT)
        return InstoreDrill(w, rows, totals, instore_revenue(totals))
