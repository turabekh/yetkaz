from datetime import date, datetime
from typing import Any

from sqlalchemy import case, func, or_, select, text, update

from app.core.payments.entities import AwaitingOrder, CashHandover, CourierCash, Payment
from app.core.payments.ports import PaymentRepo
from app.infra.db.models import CashHandoverRow, DeliveryRow, OrderRow, PaymentRow, UserRow

PAYMENT_FIELDS = (
    "id",
    "store_id",
    "order_id",
    "method",
    "amount",
    "status",
    "received_by",
    "received_at",
    "delivery_id",
    "note",
    "voided_by",
    "voided_at",
    "void_reason",
    "kind",
)
HANDOVER_FIELDS = (
    "id",
    "store_id",
    "courier_id",
    "day",
    "expected",
    "collected",
    "received",
    "difference",
    "confirmed_by",
    "confirmed_at",
    "note",
)


def to_payment(row: PaymentRow) -> Payment:
    return Payment(**{name: getattr(row, name) for name in PAYMENT_FIELDS})


def to_handover(row: CashHandoverRow) -> CashHandover:
    return CashHandover(**{name: getattr(row, name) for name in HANDOVER_FIELDS})


class SqlPaymentRepo(PaymentRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def add(self, payment: Payment) -> None:
        self.session.add(PaymentRow(**{n: getattr(payment, n) for n in PAYMENT_FIELDS}))
        await self.session.flush()

    async def save(self, payment: Payment) -> None:
        values = {n: getattr(payment, n) for n in PAYMENT_FIELDS if n not in ("id", "store_id")}
        await self.session.execute(
            update(PaymentRow)
            .where(PaymentRow.store_id == payment.store_id, PaymentRow.id == payment.id)
            .values(**values, updated_at=func.now())
        )

    async def get(self, store_id: str, payment_id: str) -> Payment | None:
        row = await self.session.scalar(
            select(PaymentRow)
            .where(PaymentRow.store_id == store_id, PaymentRow.id == payment_id)
            .execution_options(populate_existing=True)
        )
        return to_payment(row) if row else None

    async def for_order(self, store_id: str, order_id: str) -> list[Payment]:
        rows = await self.session.scalars(
            select(PaymentRow)
            .where(PaymentRow.store_id == store_id, PaymentRow.order_id == order_id)
            .order_by(PaymentRow.received_at, PaymentRow.id)
            .execution_options(populate_existing=True)
        )
        return [to_payment(r) for r in rows]

    async def received_total(self, store_id: str, order_id: str) -> int:
        total = await self.session.scalar(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (PaymentRow.kind == "refund", -PaymentRow.amount),
                            else_=PaymentRow.amount,
                        )
                    ),
                    0,
                )
            ).where(
                PaymentRow.store_id == store_id,
                PaymentRow.order_id == order_id,
                PaymentRow.status == "received",
            )
        )
        return int(total or 0)

    async def set_paid(
        self, store_id: str, order_id: str, amount_paid: int, payment_status: str
    ) -> None:
        await self.session.execute(
            update(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .values(amount_paid=amount_paid, payment_status=payment_status, updated_at=func.now())
            .execution_options(synchronize_session="fetch")
        )

    async def awaiting_transfers(self, store_id: str) -> list[AwaitingOrder]:
        rows = await self.session.execute(
            select(
                OrderRow.id,
                OrderRow.number,
                OrderRow.placed_at,
                OrderRow.status,
                OrderRow.total,
                OrderRow.customer_id,
                OrderRow.amount_paid,
            )
            .where(
                OrderRow.store_id == store_id,
                OrderRow.payment_method == "transfer",
                OrderRow.total > OrderRow.amount_paid,
                OrderRow.status != "cancelled",
            )
            .order_by(OrderRow.placed_at, OrderRow.id)
        )
        return [AwaitingOrder(*row) for row in rows.all()]

    async def cash_by_courier(
        self, store_id: str, low: datetime, high: datetime
    ) -> list[CourierCash]:
        expected = func.coalesce(DeliveryRow.cash_expected, 0)
        collected = func.coalesce(DeliveryRow.cash_collected, 0)
        rows = await self.session.execute(
            select(
                DeliveryRow.courier_id,
                func.count(),
                func.sum(expected),
                func.sum(collected),
            )
            .where(
                DeliveryRow.store_id == store_id,
                DeliveryRow.status == "delivered",
                DeliveryRow.provider == "own",
                DeliveryRow.courier_id.is_not(None),
                DeliveryRow.delivered_at >= low,
                DeliveryRow.delivered_at < high,
                or_(expected > 0, collected > 0),
            )
            .group_by(DeliveryRow.courier_id)
        )
        return [CourierCash(c, int(n), int(e), int(k)) for c, n, e, k in rows.all()]

    async def is_courier(self, store_id: str, user_id: str) -> bool:
        found = await self.session.scalar(
            select(UserRow.id).where(
                UserRow.store_id == store_id,
                UserRow.id == user_id,
                UserRow.roles.contains(["courier"]),
            )
        )
        return found is not None

    async def lock_handover(self, store_id: str, courier_id: str, day: date) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"cash_handover:{store_id}:{courier_id}:{day.isoformat()}"},
        )

    async def handovers(self, store_id: str, day: date) -> list[CashHandover]:
        rows = await self.session.scalars(
            select(CashHandoverRow)
            .where(CashHandoverRow.store_id == store_id, CashHandoverRow.day == day)
            .execution_options(populate_existing=True)
        )
        return [to_handover(r) for r in rows]

    async def add_handover(self, handover: CashHandover) -> None:
        self.session.add(CashHandoverRow(**{n: getattr(handover, n) for n in HANDOVER_FIELDS}))
        await self.session.flush()

    async def save_handover(self, handover: CashHandover) -> None:
        values = {
            n: getattr(handover, n)
            for n in HANDOVER_FIELDS
            if n not in ("id", "store_id", "courier_id", "day")
        }
        await self.session.execute(
            update(CashHandoverRow)
            .where(CashHandoverRow.store_id == handover.store_id, CashHandoverRow.id == handover.id)
            .values(**values, updated_at=func.now())
        )
