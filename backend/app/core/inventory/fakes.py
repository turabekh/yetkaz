from collections.abc import Collection, Sequence
from copy import copy
from dataclasses import replace
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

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
    Supplier,
)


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


class InMemoryReceivingRepo:
    def __init__(self) -> None:
        self.suppliers: dict[str, Supplier] = {}
        self.receipts: dict[str, Receipt] = {}
        self.receipt_lines: dict[str, ReceiptLine] = {}
        self.locks: list[str] = []
        self.inactive_products: set[str] = set()

    async def add_supplier(self, supplier: Supplier) -> None:
        self.suppliers[supplier.id] = copy(supplier)

    async def save_supplier(self, supplier: Supplier) -> None:
        self.suppliers[supplier.id] = copy(supplier)

    async def get_supplier(self, store_id: str, supplier_id: str) -> Supplier | None:
        found = self.suppliers.get(supplier_id)
        return copy(found) if found and found.store_id == store_id else None

    async def supplier_named(self, store_id: str, name: str) -> Supplier | None:
        for s in self.suppliers.values():
            if s.store_id == store_id and s.name.casefold() == name.casefold():
                return copy(s)
        return None

    async def list_suppliers(
        self, store_id: str, q: str | None, active: bool | None
    ) -> list[Supplier]:
        found = [
            copy(s)
            for s in self.suppliers.values()
            if s.store_id == store_id
            and (active is None or s.active == active)
            and (q is None or q.casefold() in s.name.casefold())
        ]
        return sorted(found, key=lambda s: s.name.casefold())

    async def next_receipt_number(self, store_id: str) -> int:
        numbers = [r.number for r in self.receipts.values() if r.store_id == store_id]
        return max(numbers, default=0) + 1

    async def add_receipt(self, receipt: Receipt) -> None:
        self.receipts[receipt.id] = copy(receipt)

    async def save_receipt(self, receipt: Receipt) -> None:
        self.receipts[receipt.id] = copy(receipt)

    async def delete_receipt(self, store_id: str, receipt_id: str) -> None:
        self.receipts.pop(receipt_id, None)
        for line_id in [k for k, v in self.receipt_lines.items() if v.receipt_id == receipt_id]:
            del self.receipt_lines[line_id]

    async def get_receipt(
        self, store_id: str, receipt_id: str, lock: bool = False
    ) -> Receipt | None:
        found = self.receipts.get(receipt_id)
        if found is None or found.store_id != store_id:
            return None
        if lock:
            self.locks.append(receipt_id)
        return copy(found)

    async def list_receipts(
        self, store_id: str, filters: ReceiptFilters, before_number: int | None, limit: int
    ) -> list[Receipt]:
        found = [
            copy(r)
            for r in self.receipts.values()
            if r.store_id == store_id
            and (filters.status is None or r.status == filters.status)
            and (filters.supplier_id is None or r.supplier_id == filters.supplier_id)
            and (filters.start is None or (r.created_at and r.created_at >= filters.start))
            and (filters.end is None or (r.created_at and r.created_at < filters.end))
            and (before_number is None or r.number < before_number)
        ]
        return sorted(found, key=lambda r: -r.number)[:limit]

    async def totals(self, store_id: str, receipt_ids: Sequence[str]) -> dict[str, ReceiptTotals]:
        result: dict[str, ReceiptTotals] = {}
        for line in self.receipt_lines.values():
            if line.receipt_id in receipt_ids:
                amount = int(
                    (line.qty * line.unit_cost).quantize(Decimal(1), rounding=ROUND_HALF_UP)
                )
                seen = result.get(line.receipt_id, ReceiptTotals(0, 0))
                result[line.receipt_id] = ReceiptTotals(seen.total + amount, seen.line_count + 1)
        return result

    async def product_active(self, store_id: str, product_id: str) -> bool | None:
        return product_id not in self.inactive_products

    async def lines(self, store_id: str, receipt_id: str) -> list[ReceiptLine]:
        found = [
            copy(x)
            for x in self.receipt_lines.values()
            if x.store_id == store_id and x.receipt_id == receipt_id
        ]
        return sorted(found, key=lambda x: (x.sort, x.id))

    async def add_lines(self, lines: Sequence[ReceiptLine]) -> None:
        for line in lines:
            self.receipt_lines[line.id] = copy(line)

    async def save_line(self, line: ReceiptLine) -> None:
        self.receipt_lines[line.id] = copy(line)

    async def delete_line(self, store_id: str, line_id: str) -> None:
        self.receipt_lines.pop(line_id, None)


class InMemoryStockDocumentRepo:
    def __init__(self) -> None:
        self.labels: dict[tuple[str, str], ProductLabel] = {}
        self.documents: list[StockDocument] = []

    async def product_label(self, store_id: str, product_id: str) -> ProductLabel | None:
        return self.labels.get((store_id, product_id))

    async def add_document(self, document: StockDocument) -> None:
        self.documents.append(replace(document))

    async def list_documents(
        self, store_id: str, filters: StockDocumentFilters, before_id: str | None, limit: int
    ) -> list[StockDocument]:
        found = [
            replace(d, product=self.labels.get((d.store_id, d.product_id)))
            for d in self.documents
            if d.store_id == store_id
            and (filters.product_id is None or d.product_id == filters.product_id)
            and (filters.kind is None or d.kind == filters.kind)
        ]
        found.sort(key=lambda d: (d.created_at, d.id), reverse=True)
        if before_id is not None:
            anchor = next((d for d in self.documents if d.id == before_id), None)
            if anchor is None:
                return []
            found = [d for d in found if (d.created_at, d.id) < (anchor.created_at, anchor.id)]
        return found[:limit]
