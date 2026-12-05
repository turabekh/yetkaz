import builtins
from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import new_id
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
from app.core.sales.errors import PosShiftAlreadyOpen, SaleClientIdTaken
from app.infra.db.models import (
    PosShiftRow,
    ProductRow,
    SaleLineRow,
    SalePaymentRow,
    SaleReturnLineRow,
    SaleReturnRow,
    SaleRow,
    UserRow,
)


def to_sale(row: SaleRow) -> Sale:
    return Sale(
        id=row.id,
        store_id=row.store_id,
        number=row.number,
        client_id=row.client_id,
        status=SaleStatus(row.status),
        payment_method=PaymentMethod(row.payment_method),
        total=row.total,
        cashier_id=row.cashier_id,
        completed_at=row.completed_at,
        voided_at=row.voided_at,
        voided_by=row.voided_by,
        void_reason=row.void_reason,
        shift_id=row.shift_id,
        cash_tendered=row.cash_tendered,
    )


class SqlSaleRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def products(self, store_id: str, product_ids: Collection[str]) -> dict[str, SaleProduct]:
        if not product_ids:
            return {}
        rows = await self.session.scalars(
            select(ProductRow).where(
                ProductRow.store_id == store_id, ProductRow.id.in_(list(product_ids))
            )
        )
        return {
            r.id: SaleProduct(
                id=r.id,
                name_uz=r.name_uz,
                name_ru=r.name_ru,
                unit=r.unit,
                step=r.step,
                is_weighed=r.is_weighed,
                price=r.price,
                last_cost=r.last_cost,
                active=r.active,
            )
            for r in rows
        }

    async def by_client_id(self, store_id: str, client_id: str) -> Sale | None:
        row = await self.session.scalar(
            select(SaleRow)
            .where(SaleRow.store_id == store_id, SaleRow.client_id == client_id)
            .execution_options(populate_existing=True)
        )
        return to_sale(row) if row else None

    async def next_number(self, store_id: str) -> int:
        # AI-CONTEXT: advisory lock serialises same client_id retries; never FOR UPDATE stores.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"sale_number:{store_id}"},
        )
        current = await self.session.scalar(
            select(func.coalesce(func.max(SaleRow.number), 0)).where(SaleRow.store_id == store_id)
        )
        return int(current) + 1

    async def add(
        self, sale: Sale, lines: Sequence[SaleLine], payments: Sequence[SalePayment]
    ) -> None:
        try:
            self.session.add(
                SaleRow(
                    id=sale.id,
                    store_id=sale.store_id,
                    number=sale.number,
                    client_id=sale.client_id,
                    status=str(sale.status),
                    payment_method=str(sale.payment_method),
                    total=sale.total,
                    cashier_id=sale.cashier_id,
                    completed_at=sale.completed_at,
                    shift_id=sale.shift_id,
                    cash_tendered=sale.cash_tendered,
                )
            )
            await self.session.flush()
        except IntegrityError as exc:
            if "uq_sales_store_id_client_id" in str(exc.orig):
                raise SaleClientIdTaken() from exc
            raise
        self.session.add_all(
            SaleLineRow(
                id=x.id,
                store_id=x.store_id,
                sale_id=x.sale_id,
                product_id=x.product_id,
                qty=x.qty,
                unit_price=x.unit_price,
                line_total=x.line_total,
                unit_cost=x.unit_cost,
                sort=x.sort,
            )
            for x in lines
        )
        self.session.add_all(
            SalePaymentRow(
                id=new_id(),
                store_id=sale.store_id,
                sale_id=sale.id,
                method=str(p.method),
                amount=p.amount,
            )
            for p in payments
        )
        await self.session.flush()

    async def get(self, store_id: str, sale_id: str, lock: bool = False) -> Sale | None:
        query = (
            select(SaleRow)
            .where(SaleRow.store_id == store_id, SaleRow.id == sale_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(key_share=True)
        row = await self.session.scalar(query)
        return to_sale(row) if row else None

    async def by_number(self, store_id: str, number: int) -> Sale | None:
        row = await self.session.scalar(
            select(SaleRow).where(SaleRow.store_id == store_id, SaleRow.number == number)
        )
        return to_sale(row) if row else None

    async def save(self, sale: Sale) -> None:
        row = await self.session.get(SaleRow, sale.id)
        if row is None or row.store_id != sale.store_id:
            return
        row.status = str(sale.status)
        row.voided_at = sale.voided_at
        row.voided_by = sale.voided_by
        row.void_reason = sale.void_reason
        await self.session.flush()

    async def lines(self, store_id: str, sale_ids: Collection[str]) -> dict[str, list[SaleLine]]:
        found: dict[str, list[SaleLine]] = {i: [] for i in sale_ids}
        if not sale_ids:
            return found
        rows = await self.session.execute(
            select(SaleLineRow, ProductRow.name_uz, ProductRow.name_ru, ProductRow.unit)
            .join(ProductRow, ProductRow.id == SaleLineRow.product_id)
            .where(SaleLineRow.store_id == store_id, SaleLineRow.sale_id.in_(list(sale_ids)))
            .order_by(SaleLineRow.sale_id, SaleLineRow.sort)
        )
        for line, name_uz, name_ru, unit in rows:
            found[line.sale_id].append(
                SaleLine(
                    id=line.id,
                    store_id=line.store_id,
                    sale_id=line.sale_id,
                    product_id=line.product_id,
                    qty=line.qty,
                    unit_price=line.unit_price,
                    line_total=line.line_total,
                    unit_cost=line.unit_cost,
                    sort=line.sort,
                    name_uz=name_uz,
                    name_ru=name_ru,
                    unit=unit,
                )
            )
        return found

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]:
        if not user_ids:
            return {}
        rows = await self.session.execute(
            select(UserRow.id, UserRow.username).where(
                UserRow.store_id == store_id, UserRow.id.in_(list(user_ids))
            )
        )
        return {str(i): str(name) for i, name in rows}

    async def list(
        self,
        store_id: str,
        start: datetime,
        end: datetime,
        cashier_id: str | None,
        status: SaleStatus | None,
    ) -> list[Sale]:
        query = select(SaleRow).where(
            SaleRow.store_id == store_id,
            SaleRow.completed_at >= start,
            SaleRow.completed_at < end,
        )
        if cashier_id is not None:
            query = query.where(SaleRow.cashier_id == cashier_id)
        if status is not None:
            query = query.where(SaleRow.status == str(status))
        rows = await self.session.scalars(query.order_by(SaleRow.number.desc()))
        return [to_sale(r) for r in rows]

    async def payments(
        self, store_id: str, sale_ids: Collection[str]
    ) -> dict[str, builtins.list[SalePayment]]:
        found: dict[str, builtins.list[SalePayment]] = {i: [] for i in sale_ids}
        if not sale_ids:
            return found
        rows = await self.session.scalars(
            select(SalePaymentRow)
            .where(SalePaymentRow.store_id == store_id, SalePaymentRow.sale_id.in_(list(sale_ids)))
            .order_by(SalePaymentRow.sale_id, SalePaymentRow.method)
        )
        for row in rows:
            found[row.sale_id].append(SalePayment(PaymentMethod(row.method), row.amount))
        return found


def to_shift(row: PosShiftRow) -> PosShift:
    return PosShift(
        id=row.id,
        store_id=row.store_id,
        cashier_id=row.cashier_id,
        status=ShiftStatus(row.status),
        opened_at=row.opened_at,
        opening_cash=row.opening_cash,
        closed_at=row.closed_at,
        closed_by=row.closed_by,
        closing_cash=row.closing_cash,
        expected_cash=row.expected_cash,
        difference=row.difference,
        note=row.note,
    )


class SqlShiftRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def open_for(self, store_id: str, cashier_id: str, lock: bool = False) -> PosShift | None:
        query = (
            select(PosShiftRow)
            .where(
                PosShiftRow.store_id == store_id,
                PosShiftRow.cashier_id == cashier_id,
                PosShiftRow.status == "open",
            )
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(read=True)
        row = await self.session.scalar(query)
        if row is None or row.status != "open":
            return None
        return to_shift(row)

    async def get(self, store_id: str, shift_id: str, lock: bool = False) -> PosShift | None:
        query = (
            select(PosShiftRow)
            .where(PosShiftRow.store_id == store_id, PosShiftRow.id == shift_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(key_share=True)
        row = await self.session.scalar(query)
        return to_shift(row) if row else None

    async def add(self, shift: PosShift) -> None:
        try:
            async with self.session.begin_nested():
                self.session.add(
                    PosShiftRow(
                        id=shift.id,
                        store_id=shift.store_id,
                        cashier_id=shift.cashier_id,
                        status=str(shift.status),
                        opened_at=shift.opened_at,
                        opening_cash=shift.opening_cash,
                    )
                )
        except IntegrityError as exc:
            if "uq_pos_shifts_one_open_per_cashier" in str(exc.orig):
                raise PosShiftAlreadyOpen() from exc
            raise

    async def save(self, shift: PosShift) -> None:
        row = await self.session.get(PosShiftRow, shift.id)
        if row is None or row.store_id != shift.store_id:
            return
        row.status = str(shift.status)
        row.closed_at = shift.closed_at
        row.closed_by = shift.closed_by
        row.closing_cash = shift.closing_cash
        row.expected_cash = shift.expected_cash
        row.difference = shift.difference
        row.note = shift.note
        await self.session.flush()

    async def totals(self, store_id: str, shift_id: str) -> ShiftTotals:
        paid = await self.session.execute(
            select(SalePaymentRow.method, func.sum(SalePaymentRow.amount))
            .join(SaleRow, SaleRow.id == SalePaymentRow.sale_id)
            .where(
                SaleRow.store_id == store_id,
                SaleRow.shift_id == shift_id,
                SaleRow.status == "completed",
            )
            .group_by(SalePaymentRow.method)
        )
        sales = {str(m): int(a or 0) for m, a in paid}
        counts = await self.session.execute(
            select(SaleRow.status, func.count())
            .where(SaleRow.store_id == store_id, SaleRow.shift_id == shift_id)
            .group_by(SaleRow.status)
        )
        by_status = {str(s): int(c) for s, c in counts}
        refunds = await self.session.execute(
            select(SaleReturnRow.refund_method, func.sum(SaleReturnRow.total), func.count())
            .where(SaleReturnRow.store_id == store_id, SaleReturnRow.shift_id == shift_id)
            .group_by(SaleReturnRow.refund_method)
        )
        back = {str(m): (int(t or 0), int(c)) for m, t, c in refunds}
        return ShiftTotals(
            cash_sales=sales.get("cash", 0),
            card_sales=sales.get("card", 0),
            cash_refunds=back.get("cash", (0, 0))[0],
            card_refunds=back.get("card", (0, 0))[0],
            sales_count=by_status.get("completed", 0),
            returns_count=sum(c for _, c in back.values()),
            voided_count=by_status.get("voided", 0),
        )

    async def list(
        self, store_id: str, start: datetime, end: datetime, cashier_id: str | None
    ) -> builtins.list[PosShift]:
        query = select(PosShiftRow).where(
            PosShiftRow.store_id == store_id,
            PosShiftRow.opened_at >= start,
            PosShiftRow.opened_at < end,
        )
        if cashier_id is not None:
            query = query.where(PosShiftRow.cashier_id == cashier_id)
        rows = await self.session.scalars(query.order_by(PosShiftRow.opened_at, PosShiftRow.id))
        return [to_shift(r) for r in rows]

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]:
        return await SqlSaleRepo(self.session).usernames(store_id, user_ids)


def to_return(row: SaleReturnRow) -> SaleReturn:
    return SaleReturn(
        id=row.id,
        store_id=row.store_id,
        number=row.number,
        sale_id=row.sale_id,
        shift_id=row.shift_id,
        cashier_id=row.cashier_id,
        client_id=row.client_id,
        refund_method=PaymentMethod(row.refund_method),
        total=row.total,
        reason=row.reason,
        created_at=row.created_at,
    )


class SqlReturnRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def by_client_id(self, store_id: str, client_id: str) -> SaleReturn | None:
        row = await self.session.scalar(
            select(SaleReturnRow)
            .where(SaleReturnRow.store_id == store_id, SaleReturnRow.client_id == client_id)
            .execution_options(populate_existing=True)
        )
        return to_return(row) if row else None

    async def next_number(self, store_id: str) -> int:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"sale_return_number:{store_id}"},
        )
        current = await self.session.scalar(
            select(func.coalesce(func.max(SaleReturnRow.number), 0)).where(
                SaleReturnRow.store_id == store_id
            )
        )
        return int(current) + 1

    async def add(self, ret: SaleReturn, lines: Sequence[SaleReturnLine]) -> None:
        try:
            async with self.session.begin_nested():
                self.session.add(
                    SaleReturnRow(
                        id=ret.id,
                        store_id=ret.store_id,
                        number=ret.number,
                        sale_id=ret.sale_id,
                        shift_id=ret.shift_id,
                        cashier_id=ret.cashier_id,
                        client_id=ret.client_id,
                        refund_method=str(ret.refund_method),
                        total=ret.total,
                        reason=ret.reason,
                        created_at=ret.created_at,
                    )
                )
        except IntegrityError as exc:
            if "uq_sale_returns_store_id_client_id" in str(exc.orig):
                raise SaleClientIdTaken() from exc
            raise
        self.session.add_all(
            SaleReturnLineRow(
                id=x.id,
                store_id=x.store_id,
                return_id=x.return_id,
                sale_line_id=x.sale_line_id,
                product_id=x.product_id,
                qty=x.qty,
                unit_price=x.unit_price,
                line_total=x.line_total,
                unit_cost=x.unit_cost,
            )
            for x in lines
        )
        await self.session.flush()

    async def get(self, store_id: str, return_id: str) -> SaleReturn | None:
        row = await self.session.scalar(
            select(SaleReturnRow).where(
                SaleReturnRow.store_id == store_id, SaleReturnRow.id == return_id
            )
        )
        return to_return(row) if row else None

    async def lines(self, store_id: str, return_id: str) -> list[SaleReturnLine]:
        rows = await self.session.execute(
            select(SaleReturnLineRow, ProductRow.name_uz, ProductRow.name_ru, ProductRow.unit)
            .join(ProductRow, ProductRow.id == SaleReturnLineRow.product_id)
            .join(SaleLineRow, SaleLineRow.id == SaleReturnLineRow.sale_line_id)
            .where(SaleReturnLineRow.store_id == store_id, SaleReturnLineRow.return_id == return_id)
            .order_by(SaleLineRow.sort)
        )
        return [
            SaleReturnLine(
                id=x.id,
                store_id=x.store_id,
                return_id=x.return_id,
                sale_line_id=x.sale_line_id,
                product_id=x.product_id,
                qty=x.qty,
                unit_price=x.unit_price,
                line_total=x.line_total,
                unit_cost=x.unit_cost,
                name_uz=name_uz,
                name_ru=name_ru,
                unit=unit,
            )
            for x, name_uz, name_ru, unit in rows
        ]

    async def returned(self, store_id: str, sale_id: str) -> dict[str, Decimal]:
        rows = await self.session.execute(
            select(SaleReturnLineRow.sale_line_id, func.sum(SaleReturnLineRow.qty))
            .join(SaleReturnRow, SaleReturnRow.id == SaleReturnLineRow.return_id)
            .where(SaleReturnRow.store_id == store_id, SaleReturnRow.sale_id == sale_id)
            .group_by(SaleReturnLineRow.sale_line_id)
        )
        return {str(i): Decimal(q) for i, q in rows}
