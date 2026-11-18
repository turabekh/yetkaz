import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.core.clock import Clock
from app.core.inventory.overview import stock_value
from app.core.reports.entities import (
    DEFAULT_RANGE_DAYS,
    MAX_OFFSET,
    MAX_RANGE_DAYS,
    DateRange,
    DayRow,
    SalesAggregate,
    SalesByCategory,
    SalesByDay,
    SalesByProduct,
    SlowMovers,
    SlowRow,
    StockValuation,
    TopOrder,
    TopSellers,
    ValuationRow,
)
from app.core.reports.errors import ReportCursorInvalid, ReportRangeInvalid
from app.core.reports.ports import SalesFactsRepo, StockValuationRepo
from app.core.timezone import STORE_TIME_ZONE

DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


def store_today(now: datetime) -> date:
    return now.astimezone(STORE_TIME_ZONE).date()


def parse_day(value: str | None, field: str) -> date | None:
    if value is None:
        return None
    if not value.isascii() or not DATE_PATTERN.fullmatch(value):
        raise ReportRangeInvalid(fields={field: "invalid"})
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ReportRangeInvalid(fields={field: "invalid"}) from exc


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(0), tzinfo=STORE_TIME_ZONE)


def resolve_range(start: str | None, end: str | None, today: date) -> DateRange:
    first = parse_day(start, "from")
    last = parse_day(end, "to")
    if last is None:
        last = today
    if first is None:
        first = last - timedelta(days=DEFAULT_RANGE_DAYS - 1)
    if first > last:
        raise ReportRangeInvalid(fields={"from": "after_to"})
    if (last - first).days + 1 > MAX_RANGE_DAYS:
        raise ReportRangeInvalid(fields={"to": "too_long"})
    if last >= date.max - timedelta(days=1):
        raise ReportRangeInvalid(fields={"to": "invalid"})
    return DateRange(first, last, day_start(first), day_start(last + timedelta(days=1)))


def parse_offset(cursor: str | None) -> int:
    if cursor is None:
        return 0
    if not cursor.isascii() or not cursor.isdigit() or len(cursor) > 16:
        raise ReportCursorInvalid()
    offset = int(cursor)
    if offset > MAX_OFFSET:
        raise ReportCursorInvalid()
    return offset


def days_between(earlier: datetime, today: date) -> int:
    return (today - store_today(earlier)).days


@dataclass
class ReportService:
    sales: SalesFactsRepo
    stock: StockValuationRepo
    clock: Clock

    def today(self) -> date:
        return store_today(self.clock.now())

    def range(self, start: str | None, end: str | None) -> DateRange:
        return resolve_range(start, end, self.today())

    async def sales_by_day(self, store_id: str, start: str | None, end: str | None) -> SalesByDay:
        r = self.range(start, end)
        found = await self.sales.by_day(store_id, r.start_at, r.end_at)
        days = [r.start + timedelta(days=i) for i in range((r.end - r.start).days + 1)]
        items = [DayRow(d, found.get(d, SalesAggregate())) for d in days]
        return SalesByDay(r, items, sum((i.sales for i in items), SalesAggregate()))

    async def sales_by_category(
        self, store_id: str, start: str | None, end: str | None
    ) -> SalesByCategory:
        r = self.range(start, end)
        items = await self.sales.by_category(store_id, r.start_at, r.end_at)
        totals = await self.sales.totals(store_id, r.start_at, r.end_at)
        return SalesByCategory(r, items, totals)

    async def sales_by_product(
        self,
        store_id: str,
        start: str | None,
        end: str | None,
        limit: int | None,
        cursor: str | None,
    ) -> SalesByProduct:
        r = self.range(start, end)
        offset = parse_offset(cursor)
        fetch = None if limit is None else limit + 1
        rows = await self.sales.by_product(
            store_id, r.start_at, r.end_at, TopOrder.REVENUE, offset, fetch
        )
        more = limit is not None and len(rows) > limit
        rows = rows[:limit] if limit is not None else rows
        totals = await self.sales.totals(store_id, r.start_at, r.end_at)
        next_cursor = str(offset + len(rows)) if more else None
        return SalesByProduct(r, rows, totals, next_cursor)

    async def top_sellers(
        self, store_id: str, start: str | None, end: str | None, limit: int, order: TopOrder
    ) -> TopSellers:
        r = self.range(start, end)
        rows = await self.sales.by_product(store_id, r.start_at, r.end_at, order, 0, limit)
        return TopSellers(r, order, rows)

    async def slow_movers(
        self, store_id: str, start: str | None, end: str | None, limit: int
    ) -> SlowMovers:
        r = self.range(start, end)
        today = self.today()
        facts = await self.sales.slow_movers(store_id, r.start_at, r.end_at, limit)
        rows = [
            SlowRow(f, days_between(f.last_sold_at, today) if f.last_sold_at else None)
            for f in facts
        ]
        rows.sort(
            key=lambda s: (
                s.fact.last_sold_at is not None,
                s.fact.last_sold_at or datetime.min.replace(tzinfo=STORE_TIME_ZONE),
                s.fact.product.name_uz,
            )
        )
        return SlowMovers(r, rows)

    async def stock_valuation(self, store_id: str) -> StockValuation:
        facts = await self.stock.valuation(store_id)
        rows = [ValuationRow(f, stock_value(f.on_hand, f.last_cost)) for f in facts]
        rows.sort(key=lambda v: (v.value is None, -(v.value or 0), v.fact.product.name_uz))
        total = sum(v.value or 0 for v in rows)
        without = sum(1 for v in rows if v.fact.last_cost is None)
        return StockValuation(self.today(), rows, total, without)
