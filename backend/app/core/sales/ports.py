from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from app.core.sales.entities import (
    PosShift,
    Sale,
    SaleLine,
    SalePayment,
    SaleProduct,
    SaleReturn,
    SaleReturnLine,
    SaleStatus,
    ShiftTotals,
)


class SaleRepo(Protocol):
    async def products(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, SaleProduct]: ...

    async def by_client_id(self, store_id: str, client_id: str) -> Sale | None: ...

    async def next_number(self, store_id: str) -> int: ...

    async def add(
        self, sale: Sale, lines: Sequence[SaleLine], payments: Sequence[SalePayment]
    ) -> None: ...

    async def get(self, store_id: str, sale_id: str, lock: bool = False) -> Sale | None: ...

    async def by_number(self, store_id: str, number: int) -> Sale | None: ...

    async def save(self, sale: Sale) -> None: ...

    async def lines(
        self, store_id: str, sale_ids: Collection[str]
    ) -> dict[str, list[SaleLine]]: ...

    async def payments(
        self, store_id: str, sale_ids: Collection[str]
    ) -> dict[str, list[SalePayment]]: ...

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]: ...

    async def list(
        self,
        store_id: str,
        start: datetime,
        end: datetime,
        cashier_id: str | None,
        status: SaleStatus | None,
    ) -> list[Sale]: ...


class ShiftRepo(Protocol):
    async def open_for(
        self, store_id: str, cashier_id: str, lock: bool = False
    ) -> PosShift | None: ...

    async def get(self, store_id: str, shift_id: str, lock: bool = False) -> PosShift | None: ...

    async def add(self, shift: PosShift) -> None: ...

    async def save(self, shift: PosShift) -> None: ...

    async def totals(self, store_id: str, shift_id: str) -> ShiftTotals: ...

    async def list(
        self, store_id: str, start: datetime, end: datetime, cashier_id: str | None
    ) -> list[PosShift]: ...

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]: ...


class ReturnRepo(Protocol):
    async def by_client_id(self, store_id: str, client_id: str) -> SaleReturn | None: ...

    async def next_number(self, store_id: str) -> int: ...

    async def add(self, ret: SaleReturn, lines: Sequence[SaleReturnLine]) -> None: ...

    async def get(self, store_id: str, return_id: str) -> SaleReturn | None: ...

    async def lines(self, store_id: str, return_id: str) -> list[SaleReturnLine]: ...

    async def returned(self, store_id: str, sale_id: str) -> dict[str, Decimal]: ...
