from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.audit.service import AuditService, store_day_start
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import (
    MovementDraft,
    MovementType,
    Receipt,
    ReceiptFilters,
    ReceiptLine,
    ReceiptStatus,
    ReceiptTotals,
    ReceiptView,
    Supplier,
)
from app.core.inventory.errors import (
    InventoryQuantityInvalid,
    ReceiptCostInvalid,
    ReceiptEmpty,
    ReceiptFieldInvalid,
    ReceiptInvalidCursor,
    ReceiptInvalidDateRange,
    ReceiptLineNotFound,
    ReceiptNotDraft,
    ReceiptNotFound,
    ReceiptNotReversible,
    ReceiptProductInactive,
    ReceiptQtyInvalid,
    ReceiptReasonInvalid,
    SupplierFieldInvalid,
    SupplierInactive,
    SupplierNameInvalid,
    SupplierNameTaken,
    SupplierNotFound,
)
from app.core.inventory.ports import ReceivingRepo
from app.core.inventory.service import MAX_COST, InventoryService, quantise

MAX_SUPPLIER_NAME = 200
MAX_TEXT = 500
MAX_PHONE = 32
MAX_LINES = 500


class Unset:
    pass


UNSET = Unset()


def line_total(line: ReceiptLine) -> int:
    return int((line.qty * line.unit_cost).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def clean_supplier_name(value: str) -> str:
    name = " ".join(value.split())
    if not 1 <= len(name) <= MAX_SUPPLIER_NAME:
        raise SupplierNameInvalid(fields={"name": "invalid"})
    return name


def clean_text(
    value: str | None, limit: int, field: str, error: type[Exception] = SupplierFieldInvalid
) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if len(text) > limit:
        raise error(fields={field: "too_long"})
    return text or None


def clean_qty(value: Decimal | int | str) -> Decimal:
    try:
        qty = quantise(value)
    except InventoryQuantityInvalid as exc:
        raise ReceiptQtyInvalid(fields={"qty": "invalid"}) from exc
    if qty <= 0:
        raise ReceiptQtyInvalid(fields={"qty": "must_be_positive"})
    return qty


def clean_cost(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_COST:
        raise ReceiptCostInvalid(fields={"unit_cost": "invalid"})
    return value


def parse_cursor(value: str | None) -> int | None:
    if value is None:
        return None
    if not value.isdigit() or len(value) > 15:
        raise ReceiptInvalidCursor()
    return int(value)


def supplier_snapshot(supplier: Supplier) -> dict:
    return {
        "name": supplier.name,
        "phone": supplier.phone,
        "note": supplier.note,
        "active": supplier.active,
    }


def header_snapshot(receipt: Receipt) -> dict:
    return {"supplier_id": receipt.supplier_id, "note": receipt.note}


@dataclass(frozen=True)
class ReceiptPage:
    items: list[tuple[Receipt, ReceiptTotals]]
    next_cursor: str | None


@dataclass
class ReceivingService:
    repo: ReceivingRepo
    inventory: InventoryService
    audit: AuditService
    clock: Clock

    async def trace(self, store_id: str, *args: Any) -> None:
        await self.audit.record(*args, store_id=store_id)

    async def list_suppliers(
        self, store_id: str, q: str | None = None, active: bool | None = None
    ) -> list[Supplier]:
        query = " ".join(q.split()) if q else None
        return await self.repo.list_suppliers(store_id, query or None, active)

    async def get_supplier(self, store_id: str, supplier_id: str) -> Supplier:
        found = await self.repo.get_supplier(store_id, supplier_id)
        if found is None:
            raise SupplierNotFound()
        return found

    async def ensure_name_free(self, store_id: str, name: str, except_id: str | None) -> None:
        existing = await self.repo.supplier_named(store_id, name)
        if existing is not None and existing.id != except_id:
            raise SupplierNameTaken(fields={"name": "taken"})

    async def create_supplier(
        self, store_id: str, name: str, phone: str | None = None, note: str | None = None
    ) -> Supplier:
        clean = clean_supplier_name(name)
        await self.ensure_name_free(store_id, clean, None)
        now = self.clock.now()
        supplier = Supplier(
            id=new_id(),
            store_id=store_id,
            name=clean,
            phone=clean_text(phone, MAX_PHONE, "phone"),
            note=clean_text(note, MAX_TEXT, "note"),
            created_at=now,
            updated_at=now,
        )
        await self.repo.add_supplier(supplier)
        await self.trace(
            store_id, "supplier.create", "supplier", supplier.id, None, supplier_snapshot(supplier)
        )
        return supplier

    async def update_supplier(
        self,
        store_id: str,
        supplier_id: str,
        name: str | Unset = UNSET,
        phone: str | Unset | None = UNSET,
        note: str | Unset | None = UNSET,
        active: bool | Unset = UNSET,
    ) -> Supplier:
        current = await self.get_supplier(store_id, supplier_id)
        changed = replace(current, updated_at=self.clock.now())
        if not isinstance(name, Unset):
            changed.name = clean_supplier_name(name)
            await self.ensure_name_free(store_id, changed.name, supplier_id)
        if not isinstance(phone, Unset):
            changed.phone = clean_text(phone, MAX_PHONE, "phone")
        if not isinstance(note, Unset):
            changed.note = clean_text(note, MAX_TEXT, "note")
        if not isinstance(active, Unset):
            changed.active = active
        if supplier_snapshot(changed) == supplier_snapshot(current):
            return current
        await self.repo.save_supplier(changed)
        await self.trace(
            store_id,
            "supplier.update",
            "supplier",
            supplier_id,
            supplier_snapshot(current),
            supplier_snapshot(changed),
        )
        return changed

    async def choosable_supplier(self, store_id: str, supplier_id: str) -> Supplier:
        supplier = await self.get_supplier(store_id, supplier_id)
        if not supplier.active:
            raise SupplierInactive(fields={"supplier_id": "inactive"})
        return supplier

    async def get_receipt(self, store_id: str, receipt_id: str, lock: bool = False) -> Receipt:
        found = await self.repo.get_receipt(store_id, receipt_id, lock)
        if found is None:
            raise ReceiptNotFound()
        return found

    async def view(self, store_id: str, receipt_id: str) -> ReceiptView:
        receipt = await self.get_receipt(store_id, receipt_id)
        return await self.view_of(receipt)

    async def view_of(self, receipt: Receipt) -> ReceiptView:
        lines = await self.repo.lines(receipt.store_id, receipt.id)
        return ReceiptView(receipt, lines, sum(line_total(x) for x in lines))

    async def draft(self, store_id: str, receipt_id: str) -> Receipt:
        receipt = await self.get_receipt(store_id, receipt_id, lock=True)
        if receipt.status is not ReceiptStatus.DRAFT:
            raise ReceiptNotDraft()
        return receipt

    async def list_receipts(
        self,
        store_id: str,
        status: ReceiptStatus | None = None,
        supplier_id: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> ReceiptPage:
        if date_from and date_to and date_from > date_to:
            raise ReceiptInvalidDateRange()
        filters = ReceiptFilters(
            status=status,
            supplier_id=supplier_id,
            start=store_day_start(date_from) if date_from else None,
            end=store_day_start(date_to + timedelta(days=1)) if date_to else None,
        )
        rows = await self.repo.list_receipts(store_id, filters, parse_cursor(cursor), limit + 1)
        page = rows[:limit]
        totals = await self.repo.totals(store_id, [r.id for r in page])
        next_cursor = str(page[-1].number) if len(rows) > limit else None
        return ReceiptPage([(r, totals.get(r.id, ReceiptTotals(0, 0))) for r in page], next_cursor)

    async def create_receipt(
        self,
        store_id: str,
        actor_id: str | None,
        supplier_id: str | None = None,
        note: str | None = None,
    ) -> ReceiptView:
        if supplier_id is not None:
            await self.choosable_supplier(store_id, supplier_id)
        clean_note = clean_text(note, MAX_TEXT, "note", ReceiptFieldInvalid)
        now = self.clock.now()
        receipt = Receipt(
            id=new_id(),
            store_id=store_id,
            number=await self.repo.next_receipt_number(store_id),
            supplier_id=supplier_id,
            note=clean_note,
            created_by=actor_id,
            created_at=now,
            updated_at=now,
        )
        await self.repo.add_receipt(receipt)
        await self.trace(
            store_id,
            "receipt.create",
            "receipt",
            receipt.id,
            None,
            {"number": receipt.number, "supplier_id": supplier_id},
        )
        return ReceiptView(receipt, [], 0)

    async def update_receipt(
        self,
        store_id: str,
        receipt_id: str,
        supplier_id: str | Unset | None = UNSET,
        note: str | Unset | None = UNSET,
    ) -> ReceiptView:
        receipt = await self.draft(store_id, receipt_id)
        before = header_snapshot(receipt)
        if not isinstance(supplier_id, Unset):
            if supplier_id is not None and supplier_id != receipt.supplier_id:
                await self.choosable_supplier(store_id, supplier_id)
            receipt.supplier_id = supplier_id
        if not isinstance(note, Unset):
            receipt.note = clean_text(note, MAX_TEXT, "note", ReceiptFieldInvalid)
        after = header_snapshot(receipt)
        if after == before:
            return await self.view_of(receipt)
        receipt.updated_at = self.clock.now()
        await self.repo.save_receipt(receipt)
        await self.trace(store_id, "receipt.update", "receipt", receipt.id, before, after)
        return await self.view_of(receipt)

    async def delete_receipt(self, store_id: str, receipt_id: str) -> None:
        receipt = await self.draft(store_id, receipt_id)
        await self.repo.delete_receipt(store_id, receipt_id)
        await self.trace(
            store_id, "receipt.delete", "receipt", receipt_id, {"number": receipt.number}, None
        )

    async def add_line(
        self,
        store_id: str,
        receipt_id: str,
        product_id: str,
        qty: Decimal | int | str,
        unit_cost: int,
        expiry_date: date | None = None,
    ) -> ReceiptView:
        receipt = await self.draft(store_id, receipt_id)
        clean = clean_qty(qty)
        cost = clean_cost(unit_cost)
        await self.inventory.require_products(store_id, [product_id])
        if await self.repo.product_active(store_id, product_id) is False:
            raise ReceiptProductInactive(fields={"product_id": "inactive"})
        lines = await self.repo.lines(store_id, receipt_id)
        if len(lines) >= MAX_LINES:
            raise ReceiptQtyInvalid(code="receipt.too_many_lines", fields={"lines": "too_many"})
        line = ReceiptLine(
            id=new_id(),
            store_id=store_id,
            receipt_id=receipt_id,
            product_id=product_id,
            qty=clean,
            unit_cost=cost,
            expiry_date=expiry_date,
            sort=max((x.sort for x in lines), default=-1) + 1,
        )
        await self.repo.add_lines([line])
        return await self.view_of(receipt)

    async def find_line(self, store_id: str, receipt_id: str, line_id: str) -> ReceiptLine:
        for line in await self.repo.lines(store_id, receipt_id):
            if line.id == line_id:
                return line
        raise ReceiptLineNotFound()

    async def update_line(
        self,
        store_id: str,
        receipt_id: str,
        line_id: str,
        qty: Decimal | int | str | Unset = UNSET,
        unit_cost: int | Unset = UNSET,
        expiry_date: date | Unset | None = UNSET,
    ) -> ReceiptView:
        receipt = await self.draft(store_id, receipt_id)
        line = await self.find_line(store_id, receipt_id, line_id)
        if not isinstance(qty, Unset):
            line.qty = clean_qty(qty)
        if not isinstance(unit_cost, Unset):
            line.unit_cost = clean_cost(unit_cost)
        if not isinstance(expiry_date, Unset):
            line.expiry_date = expiry_date
        await self.repo.save_line(line)
        return await self.view_of(receipt)

    async def remove_line(self, store_id: str, receipt_id: str, line_id: str) -> ReceiptView:
        receipt = await self.draft(store_id, receipt_id)
        await self.find_line(store_id, receipt_id, line_id)
        await self.repo.delete_line(store_id, line_id)
        return await self.view_of(receipt)

    async def post(self, store_id: str, receipt_id: str, actor_id: str | None) -> ReceiptView:
        receipt = await self.draft(store_id, receipt_id)
        lines = await self.repo.lines(store_id, receipt_id)
        if not lines:
            raise ReceiptEmpty()
        await self.inventory.post(
            store_id,
            [
                MovementDraft(
                    product_id=x.product_id,
                    qty=x.qty,
                    type=MovementType.RECEIPT,
                    ref_type="receipt",
                    ref_id=receipt.id,
                    unit_cost=x.unit_cost,
                    expiry_date=x.expiry_date,
                )
                for x in lines
            ],
            actor_id,
        )
        now = self.clock.now()
        receipt.status = ReceiptStatus.POSTED
        receipt.posted_at = now
        receipt.posted_by = actor_id
        receipt.updated_at = now
        await self.repo.save_receipt(receipt)
        total = sum(line_total(x) for x in lines)
        await self.trace(
            store_id,
            "receipt.post",
            "receipt",
            receipt.id,
            {"status": "draft"},
            {"number": receipt.number, "lines": len(lines), "total": total},
        )
        return ReceiptView(receipt, lines, total)

    async def reverse(
        self, store_id: str, receipt_id: str, reason: str, actor_id: str | None
    ) -> ReceiptView:
        why = " ".join(reason.split()) if isinstance(reason, str) else ""
        if not 1 <= len(why) <= MAX_TEXT:
            raise ReceiptReasonInvalid(fields={"reason": "invalid"})
        original = await self.get_receipt(store_id, receipt_id, lock=True)
        if (
            original.status is not ReceiptStatus.POSTED
            or original.reversed_by_id is not None
            or original.reverses_id is not None
        ):
            raise ReceiptNotReversible()
        lines = await self.repo.lines(store_id, receipt_id)
        now = self.clock.now()
        counter = Receipt(
            id=new_id(),
            store_id=store_id,
            number=await self.repo.next_receipt_number(store_id),
            status=ReceiptStatus.POSTED,
            supplier_id=original.supplier_id,
            note=why,
            posted_at=now,
            posted_by=actor_id,
            reverses_id=original.id,
            created_by=actor_id,
            created_at=now,
            updated_at=now,
        )
        await self.repo.add_receipt(counter)
        copies = [replace(x, id=new_id(), receipt_id=counter.id) for x in lines]
        await self.repo.add_lines(copies)
        await self.inventory.post(
            store_id,
            [
                MovementDraft(
                    product_id=x.product_id,
                    qty=-x.qty,
                    type=MovementType.ADJUST,
                    ref_type="receipt_reversal",
                    ref_id=counter.id,
                    unit_cost=x.unit_cost,
                    expiry_date=x.expiry_date,
                    note=why,
                )
                for x in copies
            ],
            actor_id,
        )
        original.status = ReceiptStatus.REVERSED
        original.reversed_by_id = counter.id
        original.updated_at = now
        await self.repo.save_receipt(original)
        await self.trace(
            store_id,
            "receipt.reverse",
            "receipt",
            original.id,
            {"status": "posted"},
            {"number": original.number, "counter_number": counter.number, "reason": why},
        )
        return ReceiptView(counter, copies, sum(line_total(x) for x in copies))
