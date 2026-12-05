from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.audit.service import AuditService, store_day_start
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import ZERO, MovementDraft, MovementType
from app.core.inventory.errors import InventoryProductNotFound, InventoryQuantityInvalid
from app.core.inventory.service import MAX_COST, MAX_QTY, InventoryService, quantise
from app.core.sales.entities import (
    PaymentMethod,
    Sale,
    SaleDay,
    SaleLine,
    SaleLineDraft,
    SalePayment,
    SaleStatus,
    SaleTotals,
    SaleView,
    ShiftStatus,
)
from app.core.sales.errors import (
    PosShiftClosed,
    PosShiftRequired,
    SaleEmpty,
    SaleHasReturns,
    SaleNotCompleted,
    SaleNotFound,
    SalePaymentInvalid,
    SalePaymentsMismatch,
    SaleProductInactive,
    SaleQtyInvalid,
    SaleQtyStep,
    SaleReasonInvalid,
    SaleTenderedInvalid,
    SaleTooManyLines,
    SaleTotalTooLarge,
    SaleVoidTooLate,
)
from app.core.sales.ports import ReturnRepo, SaleRepo, ShiftRepo
from app.core.timezone import STORE_TIME_ZONE

MAX_LINES = 200
MIN_REASON = 3
MAX_REASON = 500
TENDER_METHODS = (PaymentMethod.CASH, PaymentMethod.CARD)


def line_amount(qty: Decimal, unit_price: int) -> int:
    return int((qty * unit_price).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def clean_sale_qty(value: Decimal | int | str) -> Decimal:
    if isinstance(value, bool | float):
        raise SaleQtyInvalid(fields={"qty": "invalid"})
    try:
        qty = quantise(value)
    except InventoryQuantityInvalid as exc:
        raise SaleQtyInvalid(fields={"qty": "invalid"}) from exc
    if qty <= 0:
        raise SaleQtyInvalid(fields={"qty": "must_be_positive"})
    return qty


def merge_lines(lines: list[SaleLineDraft]) -> dict[str, Decimal]:
    if not lines:
        raise SaleEmpty()
    if len(lines) > MAX_LINES:
        raise SaleTooManyLines(fields={"lines": "too_many"})
    merged: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for line in lines:
        merged[line.product_id] += clean_sale_qty(line.qty)
    if any(qty > MAX_QTY for qty in merged.values()):
        raise SaleQtyInvalid(fields={"qty": "invalid"})
    return dict(merged)


def store_date(moment: Any) -> date:
    return moment.astimezone(STORE_TIME_ZONE).date()


def sale_totals(items: list[SaleView]) -> SaleTotals:
    done = [x for x in items if x.sale.status is SaleStatus.COMPLETED]
    paid = [p for x in done for p in x.payments]
    return SaleTotals(
        cash=sum(p.amount for p in paid if p.method is PaymentMethod.CASH),
        card=sum(p.amount for p in paid if p.method is PaymentMethod.CARD),
        count=len(done),
    )


def clean_money(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value <= MAX_COST else None


def clean_payments(payments: list[SalePayment], total: int) -> list[SalePayment]:
    if not 1 <= len(payments) <= len(TENDER_METHODS):
        raise SalePaymentsMismatch(fields={"payments": "count"})
    methods = [p.method for p in payments]
    if len(set(methods)) != len(methods) or any(m not in TENDER_METHODS for m in methods):
        raise SalePaymentInvalid(fields={"payments": "method"})
    if any(clean_money(p.amount) is None or p.amount <= 0 for p in payments):
        raise SalePaymentsMismatch(fields={"payments": "amount"})
    if sum(p.amount for p in payments) != total:
        raise SalePaymentsMismatch(fields={"payments": "sum", "total": str(total)})
    return sorted(payments, key=lambda p: TENDER_METHODS.index(p.method))


def payment_method_of(payments: list[SalePayment]) -> PaymentMethod:
    return payments[0].method if len(payments) == 1 else PaymentMethod.SPLIT


def check_tendered(payments: list[SalePayment], tendered: int | None) -> None:
    if tendered is None:
        return
    cash = sum(p.amount for p in payments if p.method is PaymentMethod.CASH)
    if clean_money(tendered) is None:
        raise SaleTenderedInvalid(fields={"cash_tendered": "invalid"})
    if cash == 0:
        raise SaleTenderedInvalid(fields={"cash_tendered": "no_cash"})
    if tendered < cash:
        raise SaleTenderedInvalid(fields={"cash_tendered": "short"})


@dataclass
class SaleService:
    repo: SaleRepo
    inventory: InventoryService
    audit: AuditService
    clock: Clock
    shifts: ShiftRepo
    returns: ReturnRepo

    async def view_of(self, sale: Sale) -> SaleView:
        lines = await self.repo.lines(sale.store_id, [sale.id])
        payments = await self.repo.payments(sale.store_id, [sale.id])
        names = await self.repo.usernames(
            sale.store_id, [sale.cashier_id] if sale.cashier_id else []
        )
        return SaleView(
            sale,
            lines.get(sale.id, []),
            names.get(sale.cashier_id or ""),
            payments.get(sale.id, []),
        )

    async def get(self, store_id: str, sale_id: str) -> SaleView:
        sale = await self.repo.get(store_id, sale_id)
        if sale is None:
            raise SaleNotFound()
        return await self.view_of(sale)

    async def complete(
        self,
        store_id: str,
        cashier_id: str | None,
        client_id: str,
        payment_method: str,
        lines: list[SaleLineDraft],
    ) -> tuple[SaleView, bool]:
        existing = await self.repo.by_client_id(store_id, client_id)
        if existing is not None:
            return await self.view_of(existing), False
        try:
            method = PaymentMethod(payment_method)
        except ValueError as exc:
            raise SalePaymentInvalid(fields={"payment_method": "invalid"}) from exc
        if method not in TENDER_METHODS:
            raise SalePaymentInvalid(fields={"payment_method": "invalid"})
        return await self.record(store_id, cashier_id, client_id, lines, [method], None, None)

    async def complete_pos(
        self,
        store_id: str,
        cashier_id: str,
        client_id: str,
        payments: list[SalePayment],
        cash_tendered: int | None,
        lines: list[SaleLineDraft],
    ) -> tuple[SaleView, bool]:
        existing = await self.repo.by_client_id(store_id, client_id)
        if existing is not None:
            return await self.view_of(existing), False
        shift = await self.shifts.open_for(store_id, cashier_id, lock=True)
        if shift is None:
            raise PosShiftRequired()
        return await self.record(
            store_id, cashier_id, client_id, lines, payments, cash_tendered, shift.id
        )

    async def record(
        self,
        store_id: str,
        cashier_id: str | None,
        client_id: str,
        lines: list[SaleLineDraft],
        tenders: list[PaymentMethod] | list[SalePayment],
        cash_tendered: int | None,
        shift_id: str | None,
    ) -> tuple[SaleView, bool]:
        merged = merge_lines(lines)
        products = await self.repo.products(store_id, list(merged))
        if set(merged) - set(products):
            raise InventoryProductNotFound(fields={"product_id": "not_found"})
        sale_id = new_id()
        sale_lines: list[SaleLine] = []
        for sort, (product_id, qty) in enumerate(merged.items()):
            product = products[product_id]
            if not product.active:
                raise SaleProductInactive(fields={"product_id": product_id})
            if not product.is_weighed and product.step > 0 and qty % product.step != 0:
                raise SaleQtyStep(fields={"qty": str(product.step)})
            sale_lines.append(
                SaleLine(
                    id=new_id(),
                    store_id=store_id,
                    sale_id=sale_id,
                    product_id=product_id,
                    qty=qty,
                    unit_price=product.price,
                    line_total=line_amount(qty, product.price),
                    unit_cost=product.last_cost,
                    sort=sort,
                    name_uz=product.name_uz,
                    name_ru=product.name_ru,
                    unit=product.unit,
                )
            )
        total = sum(x.line_total for x in sale_lines)
        if total > MAX_COST or any(x.line_total > MAX_COST for x in sale_lines):
            raise SaleTotalTooLarge(fields={"total": "too_large"})
        payments = [t if isinstance(t, SalePayment) else SalePayment(t, total) for t in tenders]
        if shift_id is not None:
            payments = clean_payments(payments, total)
            check_tendered(payments, cash_tendered)
        number = await self.repo.next_number(store_id)
        raced = await self.repo.by_client_id(store_id, client_id)
        if raced is not None:
            return await self.view_of(raced), False
        sale = Sale(
            id=sale_id,
            store_id=store_id,
            number=number,
            client_id=client_id,
            status=SaleStatus.COMPLETED,
            payment_method=payment_method_of(payments),
            total=total,
            cashier_id=cashier_id,
            completed_at=self.clock.now(),
            shift_id=shift_id,
            cash_tendered=cash_tendered,
        )
        await self.repo.add(sale, sale_lines, payments)
        await self.inventory.post(
            store_id,
            [
                MovementDraft(
                    product_id=x.product_id,
                    qty=-x.qty,
                    type=MovementType.SALE_INSTORE,
                    ref_type="sale",
                    ref_id=sale.id,
                    unit_cost=x.unit_cost,
                )
                for x in sale_lines
            ],
            cashier_id,
        )
        await self.audit.record(
            "sale.complete",
            "sale",
            sale.id,
            None,
            {
                "number": number,
                "total": total,
                "payment_method": str(sale.payment_method),
                "payments": [{"method": str(p.method), "amount": p.amount} for p in payments],
                "shift_id": shift_id,
                "lines": [
                    {"product_id": x.product_id, "qty": str(x.qty), "line_total": x.line_total}
                    for x in sale_lines
                ],
            },
            store_id=store_id,
        )
        names = await self.repo.usernames(store_id, [cashier_id] if cashier_id else [])
        return SaleView(sale, sale_lines, names.get(cashier_id or ""), payments), True

    async def void(
        self, store_id: str, actor_id: str | None, sale_id: str, reason: str
    ) -> SaleView:
        why = " ".join(reason.split()) if isinstance(reason, str) else ""
        if not MIN_REASON <= len(why) <= MAX_REASON:
            raise SaleReasonInvalid(fields={"reason": "invalid"})
        found = await self.repo.get(store_id, sale_id)
        if found is None:
            raise SaleNotFound()
        if found.shift_id is not None:
            shift = await self.shifts.get(store_id, found.shift_id, lock=True)
            if shift is None or shift.status is not ShiftStatus.OPEN:
                raise PosShiftClosed()
        sale = await self.repo.get(store_id, sale_id, lock=True)
        if sale is None:
            raise SaleNotFound()
        if sale.status is not SaleStatus.COMPLETED:
            raise SaleNotCompleted()
        if await self.returns.returned(store_id, sale.id):
            raise SaleHasReturns()
        now = self.clock.now()
        if store_date(sale.completed_at) != store_date(now):
            raise SaleVoidTooLate()
        lines = (await self.repo.lines(store_id, [sale.id])).get(sale.id, [])
        await self.inventory.post(
            store_id,
            [
                MovementDraft(
                    product_id=x.product_id,
                    qty=x.qty,
                    type=MovementType.RETURN,
                    ref_type="sale_void",
                    ref_id=sale.id,
                    unit_cost=x.unit_cost,
                    note=why,
                )
                for x in lines
            ],
            actor_id,
        )
        sale.status = SaleStatus.VOIDED
        sale.voided_at = now
        sale.voided_by = actor_id
        sale.void_reason = why
        await self.repo.save(sale)
        await self.audit.record(
            "sale.void",
            "sale",
            sale.id,
            {"status": "completed"},
            {"number": sale.number, "reason": why, "total": sale.total},
            store_id=store_id,
        )
        names = await self.repo.usernames(store_id, [sale.cashier_id] if sale.cashier_id else [])
        paid = await self.repo.payments(store_id, [sale.id])
        return SaleView(sale, lines, names.get(sale.cashier_id or ""), paid.get(sale.id, []))

    async def list_day(
        self,
        store_id: str,
        day: date | None = None,
        cashier_id: str | None = None,
        status: SaleStatus | None = None,
    ) -> SaleDay:
        target = day or store_date(self.clock.now())
        sales = await self.repo.list(
            store_id,
            store_day_start(target),
            store_day_start(target + timedelta(days=1)),
            cashier_id,
            status,
        )
        lines = await self.repo.lines(store_id, [s.id for s in sales])
        names = await self.repo.usernames(store_id, {s.cashier_id for s in sales if s.cashier_id})
        paid = await self.repo.payments(store_id, [s.id for s in sales])
        items = [
            SaleView(s, lines.get(s.id, []), names.get(s.cashier_id or ""), paid.get(s.id, []))
            for s in sales
        ]
        return SaleDay(items, sale_totals(items))
