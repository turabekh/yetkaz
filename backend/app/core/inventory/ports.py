from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from app.core.inventory.entities import (
    Movement,
    ProductLabel,
    Receipt,
    ReceiptFilters,
    ReceiptLine,
    ReceiptTotals,
    Reservation,
    StockDocument,
    StockDocumentFilters,
    StockLevel,
    Stocktake,
    StocktakeLine,
    Supplier,
)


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


class ReceivingRepo(Protocol):
    async def add_supplier(self, supplier: Supplier) -> None: ...

    async def save_supplier(self, supplier: Supplier) -> None: ...

    async def get_supplier(self, store_id: str, supplier_id: str) -> Supplier | None: ...

    async def supplier_named(self, store_id: str, name: str) -> Supplier | None: ...

    async def list_suppliers(
        self, store_id: str, q: str | None, active: bool | None
    ) -> list[Supplier]: ...

    async def next_receipt_number(self, store_id: str) -> int: ...

    async def add_receipt(self, receipt: Receipt) -> None: ...

    async def save_receipt(self, receipt: Receipt) -> None: ...

    async def delete_receipt(self, store_id: str, receipt_id: str) -> None: ...

    async def get_receipt(
        self, store_id: str, receipt_id: str, lock: bool = False
    ) -> Receipt | None: ...

    async def list_receipts(
        self, store_id: str, filters: ReceiptFilters, before_number: int | None, limit: int
    ) -> list[Receipt]: ...

    async def totals(
        self, store_id: str, receipt_ids: Sequence[str]
    ) -> dict[str, ReceiptTotals]: ...

    async def product_active(self, store_id: str, product_id: str) -> bool | None: ...

    async def lines(self, store_id: str, receipt_id: str) -> list[ReceiptLine]: ...

    async def add_lines(self, lines: Sequence[ReceiptLine]) -> None: ...

    async def save_line(self, line: ReceiptLine) -> None: ...

    async def delete_line(self, store_id: str, line_id: str) -> None: ...


class StockDocumentRepo(Protocol):
    async def product_label(self, store_id: str, product_id: str) -> ProductLabel | None: ...

    async def add_document(self, document: StockDocument) -> None: ...

    async def list_documents(
        self, store_id: str, filters: StockDocumentFilters, before_id: str | None, limit: int
    ) -> list[StockDocument]: ...


class StocktakeRepo(Protocol):
    async def lock_store_stocktakes(self, store_id: str) -> None: ...

    async def open_stocktake(self, store_id: str) -> Stocktake | None: ...

    async def category_name(self, store_id: str, category_id: str) -> str | None: ...

    async def scope_products(self, store_id: str, category_id: str | None) -> list[str]: ...

    async def next_number(self, store_id: str) -> int: ...

    async def add(self, stocktake: Stocktake, lines: Sequence[StocktakeLine]) -> None: ...

    async def get(
        self, store_id: str, stocktake_id: str, lock: bool = False
    ) -> Stocktake | None: ...

    async def save(self, stocktake: Stocktake) -> None: ...

    async def list_page(
        self, store_id: str, before_number: int | None, limit: int
    ) -> list[Stocktake]: ...

    async def lines(self, store_id: str, stocktake_id: str) -> list[StocktakeLine]: ...

    async def line(
        self, store_id: str, stocktake_id: str, product_id: str, lock: bool = False
    ) -> StocktakeLine | None: ...

    async def save_line(self, line: StocktakeLine) -> None: ...
