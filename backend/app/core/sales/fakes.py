from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from app.core.sales.entities import (
    PaymentMethod,
    PosShift,
    Sale,
    SaleLine,
    SalePayment,
    SaleProduct,
    SaleReturn,
    SaleReturnLine,
    SaleStatus,
    ShiftStatus,
    ShiftTotals,
)
from app.core.sales.errors import PosShiftAlreadyOpen


class InMemorySaleRepo:
    def __init__(self) -> None:
        self.catalog: dict[tuple[str, str], SaleProduct] = {}
        self.sales: dict[str, Sale] = {}
        self.sale_lines: dict[str, list[SaleLine]] = {}
        self.sale_payments: dict[str, list[SalePayment]] = {}
        self.users: dict[str, str] = {}
        self.returns: dict[str, SaleReturn] = {}
        self.return_lines: dict[str, list[SaleReturnLine]] = {}

    def add_product(self, store_id: str, product: SaleProduct) -> None:
        self.catalog[(store_id, product.id)] = product

    async def products(self, store_id: str, product_ids: Collection[str]) -> dict[str, SaleProduct]:
        return {
            p: self.catalog[(store_id, p)] for p in product_ids if (store_id, p) in self.catalog
        }

    async def by_client_id(self, store_id: str, client_id: str) -> Sale | None:
        for sale in self.sales.values():
            if sale.store_id == store_id and sale.client_id == client_id:
                return replace(sale)
        return None

    async def next_number(self, store_id: str) -> int:
        return 1 + max((s.number for s in self.sales.values() if s.store_id == store_id), default=0)

    async def add(
        self, sale: Sale, lines: Sequence[SaleLine], payments: Sequence[SalePayment]
    ) -> None:
        self.sales[sale.id] = replace(sale)
        self.sale_lines[sale.id] = list(lines)
        self.sale_payments[sale.id] = list(payments)

    async def get(self, store_id: str, sale_id: str, lock: bool = False) -> Sale | None:
        sale = self.sales.get(sale_id)
        return replace(sale) if sale and sale.store_id == store_id else None

    async def by_number(self, store_id: str, number: int) -> Sale | None:
        for sale in self.sales.values():
            if sale.store_id == store_id and sale.number == number:
                return replace(sale)
        return None

    async def save(self, sale: Sale) -> None:
        self.sales[sale.id] = replace(sale)

    async def lines(self, store_id: str, sale_ids: Collection[str]) -> dict[str, list[SaleLine]]:
        return {i: list(self.sale_lines.get(i, [])) for i in sale_ids}

    async def payments(
        self, store_id: str, sale_ids: Collection[str]
    ) -> dict[str, list[SalePayment]]:
        return {i: list(self.sale_payments.get(i, [])) for i in sale_ids}

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]:
        return {u: self.users[u] for u in user_ids if u in self.users}

    async def list(
        self,
        store_id: str,
        start: datetime,
        end: datetime,
        cashier_id: str | None,
        status: SaleStatus | None,
    ) -> list[Sale]:
        found = [
            replace(s)
            for s in self.sales.values()
            if s.store_id == store_id
            and start <= s.completed_at < end
            and (cashier_id is None or s.cashier_id == cashier_id)
            and (status is None or s.status is status)
        ]
        return sorted(found, key=lambda s: s.number, reverse=True)


class InMemoryShiftRepo:
    def __init__(self, sales: InMemorySaleRepo) -> None:
        self.sales = sales
        self.shifts: dict[str, PosShift] = {}

    async def open_for(self, store_id: str, cashier_id: str, lock: bool = False) -> PosShift | None:
        for shift in self.shifts.values():
            if (
                shift.store_id == store_id
                and shift.cashier_id == cashier_id
                and shift.status is ShiftStatus.OPEN
            ):
                return replace(shift)
        return None

    async def get(self, store_id: str, shift_id: str, lock: bool = False) -> PosShift | None:
        shift = self.shifts.get(shift_id)
        return replace(shift) if shift and shift.store_id == store_id else None

    async def add(self, shift: PosShift) -> None:
        if await self.open_for(shift.store_id, shift.cashier_id):
            raise PosShiftAlreadyOpen()
        self.shifts[shift.id] = replace(shift)

    async def save(self, shift: PosShift) -> None:
        self.shifts[shift.id] = replace(shift)

    async def totals(self, store_id: str, shift_id: str) -> ShiftTotals:
        sales = [
            s
            for s in self.sales.sales.values()
            if s.store_id == store_id and s.shift_id == shift_id
        ]
        done = [s for s in sales if s.status is SaleStatus.COMPLETED]
        paid = [p for s in done for p in self.sales.sale_payments.get(s.id, [])]
        rets = [r for r in self.sales.returns.values() if r.shift_id == shift_id]
        return ShiftTotals(
            cash_sales=sum(p.amount for p in paid if p.method is PaymentMethod.CASH),
            card_sales=sum(p.amount for p in paid if p.method is PaymentMethod.CARD),
            cash_refunds=sum(r.total for r in rets if r.refund_method is PaymentMethod.CASH),
            card_refunds=sum(r.total for r in rets if r.refund_method is PaymentMethod.CARD),
            sales_count=len(done),
            returns_count=len(rets),
            voided_count=len(sales) - len(done),
        )

    async def list(
        self, store_id: str, start: datetime, end: datetime, cashier_id: str | None
    ) -> list[PosShift]:
        found = [
            replace(s)
            for s in self.shifts.values()
            if s.store_id == store_id
            and start <= s.opened_at < end
            and (cashier_id is None or s.cashier_id == cashier_id)
        ]
        return sorted(found, key=lambda s: s.opened_at)

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]:
        return await self.sales.usernames(store_id, user_ids)


class InMemoryReturnRepo:
    def __init__(self, sales: InMemorySaleRepo) -> None:
        self.sales = sales

    async def by_client_id(self, store_id: str, client_id: str) -> SaleReturn | None:
        for ret in self.sales.returns.values():
            if ret.store_id == store_id and ret.client_id == client_id:
                return replace(ret)
        return None

    async def next_number(self, store_id: str) -> int:
        rets = self.sales.returns.values()
        return 1 + max((r.number for r in rets if r.store_id == store_id), default=0)

    async def add(self, ret: SaleReturn, lines: Sequence[SaleReturnLine]) -> None:
        self.sales.returns[ret.id] = replace(ret)
        self.sales.return_lines[ret.id] = list(lines)

    async def get(self, store_id: str, return_id: str) -> SaleReturn | None:
        ret = self.sales.returns.get(return_id)
        return replace(ret) if ret and ret.store_id == store_id else None

    async def lines(self, store_id: str, return_id: str) -> list[SaleReturnLine]:
        return list(self.sales.return_lines.get(return_id, []))

    async def returned(self, store_id: str, sale_id: str) -> dict[str, Decimal]:
        found: dict[str, Decimal] = {}
        for ret in self.sales.returns.values():
            if ret.store_id == store_id and ret.sale_id == sale_id:
                for x in self.sales.return_lines[ret.id]:
                    found[x.sale_line_id] = found.get(x.sale_line_id, Decimal(0)) + x.qty
        return found
