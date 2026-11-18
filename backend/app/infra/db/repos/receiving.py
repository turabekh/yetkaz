from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.inventory.entities import (
    Receipt,
    ReceiptFilters,
    ReceiptLine,
    ReceiptStatus,
    ReceiptTotals,
    Supplier,
)
from app.core.inventory.errors import (
    InventoryProductNotFound,
    ReceiptCostInvalid,
    ReceiptNotReversible,
    ReceiptQtyInvalid,
    SupplierNameTaken,
    SupplierNotFound,
)
from app.infra.db.models import ProductRow, ReceiptLineRow, ReceiptRow, SupplierRow

RECEIVING_CONSTRAINT_ERRORS = {
    "uq_suppliers_store_id_lower_name": lambda: SupplierNameTaken(fields={"name": "taken"}),
    "fk_receipts_supplier_id_suppliers": lambda: SupplierNotFound(),
    "uq_receipts_reverses_id": lambda: ReceiptNotReversible(),
    "uq_receipts_reversed_by_id": lambda: ReceiptNotReversible(),
    "ck_receipt_lines_qty_positive": lambda: ReceiptQtyInvalid(fields={"qty": "must_be_positive"}),
    "ck_receipt_lines_unit_cost_not_negative": lambda: ReceiptCostInvalid(
        fields={"unit_cost": "invalid"}
    ),
    "fk_receipt_lines_product_id_products": lambda: InventoryProductNotFound(
        fields={"product_id": "not_found"}
    ),
}


@contextmanager
def receiving_constraints() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        for constraint, error in RECEIVING_CONSTRAINT_ERRORS.items():
            if constraint in str(exc.orig):
                raise error() from exc
        raise


def to_supplier(row: SupplierRow) -> Supplier:
    return Supplier(
        id=row.id,
        store_id=row.store_id,
        name=row.name,
        phone=row.phone,
        note=row.note,
        active=row.active,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_receipt(row: ReceiptRow) -> Receipt:
    return Receipt(
        id=row.id,
        store_id=row.store_id,
        number=row.number,
        status=ReceiptStatus(row.status),
        supplier_id=row.supplier_id,
        note=row.note,
        posted_at=row.posted_at,
        posted_by=row.posted_by,
        reverses_id=row.reverses_id,
        reversed_by_id=row.reversed_by_id,
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def to_line(row: ReceiptLineRow) -> ReceiptLine:
    return ReceiptLine(
        id=row.id,
        store_id=row.store_id,
        receipt_id=row.receipt_id,
        product_id=row.product_id,
        qty=row.qty,
        unit_cost=row.unit_cost,
        expiry_date=row.expiry_date,
        sort=row.sort,
    )


def receipt_values(receipt: Receipt) -> dict:
    return {
        "number": receipt.number,
        "supplier_id": receipt.supplier_id,
        "status": str(receipt.status),
        "note": receipt.note,
        "posted_at": receipt.posted_at,
        "posted_by": receipt.posted_by,
        "reverses_id": receipt.reverses_id,
        "reversed_by_id": receipt.reversed_by_id,
        "created_by": receipt.created_by,
        "updated_at": receipt.updated_at,
    }


class SqlReceivingRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_supplier(self, supplier: Supplier) -> None:
        with receiving_constraints():
            self.session.add(
                SupplierRow(
                    id=supplier.id,
                    store_id=supplier.store_id,
                    name=supplier.name,
                    phone=supplier.phone,
                    note=supplier.note,
                    active=supplier.active,
                    created_at=supplier.created_at,
                    updated_at=supplier.updated_at,
                )
            )
            await self.session.flush()

    async def save_supplier(self, supplier: Supplier) -> None:
        with receiving_constraints():
            await self.session.execute(
                update(SupplierRow)
                .where(SupplierRow.store_id == supplier.store_id, SupplierRow.id == supplier.id)
                .values(
                    name=supplier.name,
                    phone=supplier.phone,
                    note=supplier.note,
                    active=supplier.active,
                    updated_at=supplier.updated_at,
                )
                .execution_options(synchronize_session=False)
            )

    async def get_supplier(self, store_id: str, supplier_id: str) -> Supplier | None:
        row = await self.session.scalar(
            select(SupplierRow)
            .where(SupplierRow.store_id == store_id, SupplierRow.id == supplier_id)
            .execution_options(populate_existing=True)
        )
        return to_supplier(row) if row else None

    async def supplier_named(self, store_id: str, name: str) -> Supplier | None:
        row = await self.session.scalar(
            select(SupplierRow).where(
                SupplierRow.store_id == store_id, func.lower(SupplierRow.name) == name.lower()
            )
        )
        return to_supplier(row) if row else None

    async def list_suppliers(
        self, store_id: str, q: str | None, active: bool | None
    ) -> list[Supplier]:
        query = select(SupplierRow).where(SupplierRow.store_id == store_id)
        if active is not None:
            query = query.where(SupplierRow.active == active)
        if q:
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            query = query.where(SupplierRow.name.ilike(f"%{escaped}%", escape="\\"))
        rows = await self.session.scalars(
            query.order_by(func.lower(SupplierRow.name), SupplierRow.id).limit(1000)
        )
        return [to_supplier(r) for r in rows]

    async def next_receipt_number(self, store_id: str) -> int:
        # AI-CONTEXT: advisory lock; FOR UPDATE on stores deadlocks against FK key-share locks.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"receipt_number:{store_id}"},
        )
        current = await self.session.scalar(
            select(func.coalesce(func.max(ReceiptRow.number), 0)).where(
                ReceiptRow.store_id == store_id
            )
        )
        return int(current) + 1

    async def add_receipt(self, receipt: Receipt) -> None:
        with receiving_constraints():
            self.session.add(
                ReceiptRow(
                    id=receipt.id,
                    store_id=receipt.store_id,
                    created_at=receipt.created_at,
                    **receipt_values(receipt),
                )
            )
            await self.session.flush()

    async def save_receipt(self, receipt: Receipt) -> None:
        with receiving_constraints():
            await self.session.execute(
                update(ReceiptRow)
                .where(ReceiptRow.store_id == receipt.store_id, ReceiptRow.id == receipt.id)
                .values(**receipt_values(receipt))
                .execution_options(synchronize_session=False)
            )

    async def delete_receipt(self, store_id: str, receipt_id: str) -> None:
        await self.session.execute(
            delete(ReceiptRow)
            .where(ReceiptRow.store_id == store_id, ReceiptRow.id == receipt_id)
            .execution_options(synchronize_session=False)
        )

    async def get_receipt(
        self, store_id: str, receipt_id: str, lock: bool = False
    ) -> Receipt | None:
        query = select(ReceiptRow).where(
            ReceiptRow.store_id == store_id, ReceiptRow.id == receipt_id
        )
        if lock:
            query = query.with_for_update()
        row = await self.session.scalar(query.execution_options(populate_existing=True))
        return to_receipt(row) if row else None

    async def list_receipts(
        self, store_id: str, filters: ReceiptFilters, before_number: int | None, limit: int
    ) -> list[Receipt]:
        query = select(ReceiptRow).where(ReceiptRow.store_id == store_id)
        if filters.status is not None:
            query = query.where(ReceiptRow.status == str(filters.status))
        if filters.supplier_id is not None:
            query = query.where(ReceiptRow.supplier_id == filters.supplier_id)
        if filters.start is not None:
            query = query.where(ReceiptRow.created_at >= filters.start)
        if filters.end is not None:
            query = query.where(ReceiptRow.created_at < filters.end)
        if before_number is not None:
            query = query.where(ReceiptRow.number < before_number)
        rows = await self.session.scalars(query.order_by(ReceiptRow.number.desc()).limit(limit))
        return [to_receipt(r) for r in rows]

    async def totals(self, store_id: str, receipt_ids: Sequence[str]) -> dict[str, ReceiptTotals]:
        if not receipt_ids:
            return {}
        rows = await self.session.execute(
            select(
                ReceiptLineRow.receipt_id,
                func.sum(func.round(ReceiptLineRow.qty * ReceiptLineRow.unit_cost)),
                func.count(ReceiptLineRow.id),
            )
            .where(
                ReceiptLineRow.store_id == store_id,
                ReceiptLineRow.receipt_id.in_(list(receipt_ids)),
            )
            .group_by(ReceiptLineRow.receipt_id)
        )
        return {
            receipt_id: ReceiptTotals(int(total), int(count)) for receipt_id, total, count in rows
        }

    async def product_active(self, store_id: str, product_id: str) -> bool | None:
        return await self.session.scalar(
            select(ProductRow.active).where(
                ProductRow.store_id == store_id, ProductRow.id == product_id
            )
        )

    async def lines(self, store_id: str, receipt_id: str) -> list[ReceiptLine]:
        rows = await self.session.scalars(
            select(ReceiptLineRow)
            .where(ReceiptLineRow.store_id == store_id, ReceiptLineRow.receipt_id == receipt_id)
            .order_by(ReceiptLineRow.sort, ReceiptLineRow.id)
            .execution_options(populate_existing=True)
        )
        return [to_line(r) for r in rows]

    async def add_lines(self, lines: Sequence[ReceiptLine]) -> None:
        if not lines:
            return
        with receiving_constraints():
            for line in lines:
                self.session.add(
                    ReceiptLineRow(
                        id=line.id,
                        store_id=line.store_id,
                        receipt_id=line.receipt_id,
                        product_id=line.product_id,
                        qty=line.qty,
                        unit_cost=line.unit_cost,
                        expiry_date=line.expiry_date,
                        sort=line.sort,
                    )
                )
            await self.session.flush()

    async def save_line(self, line: ReceiptLine) -> None:
        with receiving_constraints():
            await self.session.execute(
                update(ReceiptLineRow)
                .where(ReceiptLineRow.store_id == line.store_id, ReceiptLineRow.id == line.id)
                .values(qty=line.qty, unit_cost=line.unit_cost, expiry_date=line.expiry_date)
                .execution_options(synchronize_session=False)
            )

    async def delete_line(self, store_id: str, line_id: str) -> None:
        await self.session.execute(
            delete(ReceiptLineRow)
            .where(ReceiptLineRow.store_id == store_id, ReceiptLineRow.id == line_id)
            .execution_options(synchronize_session=False)
        )
