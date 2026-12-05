from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import ZERO, MovementDraft, MovementType
from app.core.inventory.ports import SettingsReader
from app.core.inventory.service import InventoryService
from app.core.sales.entities import (
    PaymentMethod,
    Receipt,
    ReceiptLine,
    ReturnableSale,
    ReturnLineDraft,
    ReturnView,
    SalePayment,
    SaleReturn,
    SaleReturnLine,
    SaleStatus,
)
from app.core.sales.errors import (
    PosShiftRequired,
    SaleEmpty,
    SaleNotFound,
    SalePaymentInvalid,
    SaleQtyStep,
    SaleReasonInvalid,
    SaleReturnExceeds,
    SaleReturnLineInvalid,
    SaleReturnNotFound,
    SaleReturnTooLate,
    SaleReturnVoided,
    SaleTooManyLines,
)
from app.core.sales.ports import ReturnRepo, SaleRepo, ShiftRepo
from app.core.sales.quick_sell import (
    MAX_LINES,
    MAX_REASON,
    MIN_REASON,
    TENDER_METHODS,
    SaleService,
    clean_sale_qty,
    line_amount,
    store_date,
)

RETURN_DAYS_KEY = "pos.return_days"
HEADER_KEY = "pos.receipt_header"
FOOTER_KEY = "pos.receipt_footer"
STORE_NAME_KEY = "store.name"


def refund_amount(already: Decimal, qty: Decimal, unit_price: int) -> int:
    return line_amount(already + qty, unit_price) - line_amount(already, unit_price)


def merge_return_lines(lines: list[ReturnLineDraft]) -> dict[str, Decimal]:
    if not lines:
        raise SaleEmpty()
    if len(lines) > MAX_LINES:
        raise SaleTooManyLines(fields={"lines": "too_many"})
    merged: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for line in lines:
        merged[line.sale_line_id] += clean_sale_qty(line.qty)
    return dict(merged)


@dataclass
class PosService:
    sales: SaleService
    repo: SaleRepo
    returns: ReturnRepo
    shifts: ShiftRepo
    inventory: InventoryService
    audit: AuditService
    clock: Clock
    settings: SettingsReader

    async def lookup(self, store_id: str, number: int) -> ReturnableSale:
        sale = await self.repo.by_number(store_id, number)
        if sale is None:
            raise SaleNotFound()
        view = await self.sales.view_of(sale)
        return ReturnableSale(view, await self.returns.returned(store_id, sale.id))

    async def return_view(self, ret: SaleReturn) -> ReturnView:
        sale = await self.repo.get(ret.store_id, ret.sale_id)
        names = await self.repo.usernames(ret.store_id, [ret.cashier_id])
        return ReturnView(
            ret,
            await self.returns.lines(ret.store_id, ret.id),
            sale.number if sale else 0,
            names.get(ret.cashier_id),
        )

    async def return_sale(
        self,
        store_id: str,
        cashier_id: str,
        client_id: str,
        sale_id: str,
        refund_method: str,
        reason: str,
        lines: list[ReturnLineDraft],
    ) -> tuple[ReturnView, bool]:
        existing = await self.returns.by_client_id(store_id, client_id)
        if existing is not None:
            return await self.return_view(existing), False
        try:
            method = PaymentMethod(refund_method)
        except ValueError as exc:
            raise SalePaymentInvalid(fields={"refund_method": "invalid"}) from exc
        if method not in TENDER_METHODS:
            raise SalePaymentInvalid(fields={"refund_method": "invalid"})
        why = " ".join(reason.split()) if isinstance(reason, str) else ""
        if not MIN_REASON <= len(why) <= MAX_REASON:
            raise SaleReasonInvalid(fields={"reason": "invalid"})
        merged = merge_return_lines(lines)
        shift = await self.shifts.open_for(store_id, cashier_id, lock=True)
        if shift is None:
            raise PosShiftRequired()
        sale = await self.repo.get(store_id, sale_id, lock=True)
        if sale is None:
            raise SaleNotFound()
        raced = await self.returns.by_client_id(store_id, client_id)
        if raced is not None:
            return await self.return_view(raced), False
        if sale.status is not SaleStatus.COMPLETED:
            raise SaleReturnVoided()
        now = self.clock.now()
        days = int(await self.settings.get(RETURN_DAYS_KEY, store_id))
        if (store_date(now) - store_date(sale.completed_at)).days > days:
            raise SaleReturnTooLate(fields={"days": str(days)})
        sold = {x.id: x for x in (await self.repo.lines(store_id, [sale.id])).get(sale.id, [])}
        if set(merged) - set(sold):
            raise SaleReturnLineInvalid(fields={"sale_line_id": "not_in_sale"})
        products = await self.repo.products(store_id, {sold[i].product_id for i in merged})
        returned = await self.returns.returned(store_id, sale.id)
        return_id = new_id()
        return_lines: list[SaleReturnLine] = []
        for line_id, qty in merged.items():
            line = sold[line_id]
            already = returned.get(line_id, ZERO)
            if already + qty > line.qty:
                raise SaleReturnExceeds(
                    fields={"sale_line_id": line_id, "left": str(line.qty - already)}
                )
            product = products.get(line.product_id)
            if (
                product is not None
                and not product.is_weighed
                and product.step > 0
                and qty % product.step != 0
            ):
                raise SaleQtyStep(fields={"qty": str(product.step)})
            return_lines.append(
                SaleReturnLine(
                    id=new_id(),
                    store_id=store_id,
                    return_id=return_id,
                    sale_line_id=line_id,
                    product_id=line.product_id,
                    qty=qty,
                    unit_price=line.unit_price,
                    line_total=refund_amount(already, qty, line.unit_price),
                    unit_cost=line.unit_cost,
                    name_uz=line.name_uz,
                    name_ru=line.name_ru,
                    unit=line.unit,
                )
            )
        ret = SaleReturn(
            id=return_id,
            store_id=store_id,
            number=await self.returns.next_number(store_id),
            sale_id=sale.id,
            shift_id=shift.id,
            cashier_id=cashier_id,
            client_id=client_id,
            refund_method=method,
            total=sum(x.line_total for x in return_lines),
            reason=why,
            created_at=now,
        )
        await self.returns.add(ret, return_lines)
        await self.inventory.post(
            store_id,
            [
                MovementDraft(
                    product_id=x.product_id,
                    qty=x.qty,
                    type=MovementType.RETURN,
                    ref_type="sale_return",
                    ref_id=ret.id,
                    unit_cost=x.unit_cost,
                    note=why,
                )
                for x in return_lines
            ],
            cashier_id,
        )
        await self.audit.record(
            "pos.return",
            "sale_return",
            ret.id,
            None,
            {
                "number": ret.number,
                "sale_id": sale.id,
                "sale_number": sale.number,
                "shift_id": shift.id,
                "refund_method": str(method),
                "total": ret.total,
                "reason": why,
                "lines": [
                    {"sale_line_id": x.sale_line_id, "qty": str(x.qty), "line_total": x.line_total}
                    for x in return_lines
                ],
            },
            store_id=store_id,
        )
        names = await self.repo.usernames(store_id, [cashier_id])
        return ReturnView(ret, return_lines, sale.number, names.get(cashier_id)), True

    async def texts(self, store_id: str) -> tuple[str, str, str]:
        return (
            str(await self.settings.get(HEADER_KEY, store_id) or ""),
            str(await self.settings.get(FOOTER_KEY, store_id) or ""),
            str(await self.settings.get(STORE_NAME_KEY, store_id) or ""),
        )

    async def sale_receipt(self, store_id: str, sale_id: str) -> Receipt:
        view = await self.sales.get(store_id, sale_id)
        header, footer, name = await self.texts(store_id)
        sale = view.sale
        return Receipt(
            kind="sale",
            id=sale.id,
            number=sale.number,
            at=sale.completed_at,
            cashier=view.cashier_username,
            lines=[
                ReceiptLine(x.name_uz, x.name_ru, x.unit, x.qty, x.unit_price, x.line_total)
                for x in view.lines
            ],
            total=sale.total,
            payments=view.payments,
            cash_tendered=sale.cash_tendered,
            change=view.change,
            header=header,
            footer=footer,
            store_name=name,
            status=str(sale.status),
        )

    async def return_receipt(self, store_id: str, return_id: str) -> Receipt:
        ret = await self.returns.get(store_id, return_id)
        if ret is None:
            raise SaleReturnNotFound()
        view = await self.return_view(ret)
        header, footer, name = await self.texts(store_id)
        return Receipt(
            kind="return",
            id=ret.id,
            number=ret.number,
            at=ret.created_at,
            cashier=view.cashier_username,
            lines=[
                ReceiptLine(x.name_uz, x.name_ru, x.unit, x.qty, x.unit_price, x.line_total)
                for x in view.lines
            ],
            total=ret.total,
            payments=[SalePayment(ret.refund_method, ret.total)],
            cash_tendered=None,
            change=None,
            header=header,
            footer=footer,
            store_name=name,
            status="returned",
            sale_number=view.sale_number,
        )
