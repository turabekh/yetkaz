from datetime import date, datetime
from typing import Protocol

from app.core.reports.entities import (
    CategoryRow,
    ProductSalesRow,
    SalesAggregate,
    SlowFact,
    TopOrder,
    ValuationFact,
)


class SalesFactsRepo(Protocol):
    async def by_day(
        self, store_id: str, start_at: datetime, end_at: datetime
    ) -> dict[date, SalesAggregate]: ...

    async def by_category(
        self, store_id: str, start_at: datetime, end_at: datetime
    ) -> list[CategoryRow]: ...

    async def by_product(
        self,
        store_id: str,
        start_at: datetime,
        end_at: datetime,
        order: TopOrder,
        offset: int,
        limit: int | None,
    ) -> list[ProductSalesRow]: ...

    async def totals(
        self, store_id: str, start_at: datetime, end_at: datetime
    ) -> SalesAggregate: ...

    async def slow_movers(
        self, store_id: str, start_at: datetime, end_at: datetime, limit: int
    ) -> list[SlowFact]: ...


class StockValuationRepo(Protocol):
    async def valuation(self, store_id: str) -> list[ValuationFact]: ...
