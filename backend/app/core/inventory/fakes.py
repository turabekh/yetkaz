from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.core.inventory.entities import Movement, Reservation, StockLevel


class InMemoryInventoryRepo:
    def __init__(self) -> None:
        self.products: dict[tuple[str, str], Decimal | None] = {}
        self.stock: dict[tuple[str, str], StockLevel] = {}
        self.movements: list[Movement] = []
        self.reservations: list[Reservation] = []
        self.last_costs: dict[tuple[str, str], int] = {}
        self.lock_calls: list[list[str]] = []

    def add_product(self, store_id: str, product_id: str, threshold: Decimal | None = None) -> None:
        self.products[(store_id, product_id)] = threshold

    async def thresholds(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Decimal | None]:
        return {
            p: self.products[(store_id, p)] for p in product_ids if (store_id, p) in self.products
        }

    async def lock_levels(self, store_id: str, product_ids: Sequence[str]) -> dict[str, StockLevel]:
        self.lock_calls.append(list(product_ids))
        return {
            p: replace(self.stock.get((store_id, p)) or StockLevel(store_id, p))
            for p in product_ids
        }

    async def add_movements(self, movements: Sequence[Movement]) -> None:
        self.movements.extend(movements)

    async def save_levels(self, levels: Sequence[StockLevel]) -> None:
        for level in levels:
            self.stock[(level.store_id, level.product_id)] = replace(level)

    async def set_last_cost(self, store_id: str, product_id: str, unit_cost: int) -> None:
        self.last_costs[(store_id, product_id)] = unit_cost

    async def levels(self, store_id: str, product_ids: Collection[str]) -> dict[str, StockLevel]:
        return {
            p: replace(self.stock[(store_id, p)])
            for p in product_ids
            if (store_id, p) in self.stock
        }

    async def add_reservations(self, reservations: Sequence[Reservation]) -> None:
        self.reservations.extend(replace(r) for r in reservations)

    async def open_reservations(
        self, store_id: str, ref_type: str, ref_id: str, product_id: str | None = None
    ) -> list[Reservation]:
        return [
            replace(r)
            for r in self.reservations
            if r.store_id == store_id
            and r.ref_type == ref_type
            and r.ref_id == ref_id
            and r.released_at is None
            and (product_id is None or r.product_id == product_id)
        ]

    async def mark_released(
        self, store_id: str, reservation_ids: Collection[str], at: datetime
    ) -> None:
        for r in self.reservations:
            if r.store_id == store_id and r.id in reservation_ids:
                r.released_at = at


class FakeSettings:
    def __init__(self, values: dict[str, Any] | None = None) -> None:
        self.values = {"inventory.allow_negative": True, "inventory.low_default": Decimal(0)}
        self.values.update(values or {})

    async def get(self, key: str, store_id: str | None = None) -> Any:
        return self.values[key]
