from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from app.core.inventory.entities import Movement, Reservation, StockLevel


class InventoryRepo(Protocol):
    async def thresholds(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Decimal | None]: ...

    async def lock_levels(
        self, store_id: str, product_ids: Sequence[str]
    ) -> dict[str, StockLevel]: ...

    async def add_movements(self, movements: Sequence[Movement]) -> None: ...

    async def save_levels(self, levels: Sequence[StockLevel]) -> None: ...

    async def set_last_cost(self, store_id: str, product_id: str, unit_cost: int) -> None: ...

    async def levels(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, StockLevel]: ...

    async def add_reservations(self, reservations: Sequence[Reservation]) -> None: ...

    async def open_reservations(
        self, store_id: str, ref_type: str, ref_id: str, product_id: str | None = None
    ) -> list[Reservation]: ...

    async def mark_released(
        self, store_id: str, reservation_ids: Collection[str], at: datetime
    ) -> None: ...


class SettingsReader(Protocol):
    async def get(self, key: str, store_id: str | None = None) -> Any: ...
