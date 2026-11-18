from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Protocol

from app.core.sales.entities import Sale, SaleLine, SaleProduct, SaleStatus


class SaleRepo(Protocol):
    async def products(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, SaleProduct]: ...

    async def by_client_id(self, store_id: str, client_id: str) -> Sale | None: ...

    async def next_number(self, store_id: str) -> int: ...

    async def add(self, sale: Sale, lines: Sequence[SaleLine]) -> None: ...

    async def get(self, store_id: str, sale_id: str, lock: bool = False) -> Sale | None: ...

    async def save(self, sale: Sale) -> None: ...

    async def lines(
        self, store_id: str, sale_ids: Collection[str]
    ) -> dict[str, list[SaleLine]]: ...

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]: ...

    async def list(
        self,
        store_id: str,
        start: datetime,
        end: datetime,
        cashier_id: str | None,
        status: SaleStatus | None,
    ) -> list[Sale]: ...
