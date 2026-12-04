from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.orders.errors import OrderNotFound
from app.core.orders.machine import Actor
from app.core.orders.payment_due import amount_due, payment_status_for, refund_due
from app.core.orders.placement import Order, OrderStatus
from app.core.orders.status import OrderActor, OrderAdminRepo, PersonRef
from app.core.payments.entities import (
    AwaitingTransfer,
    CashHandover,
    CashReport,
    CashTotals,
    CourierCash,
    CourierCashLine,
    HandoverView,
    Payment,
    PaymentKind,
    PaymentMethod,
    PaymentState,
    PaymentView,
)
from app.core.payments.errors import (
    CashCourierInvalid,
    CashDayInvalid,
    CashHandoverLocked,
    PaymentAlreadyPaid,
    PaymentAlreadyVoided,
    PaymentAmountMismatch,
    PaymentForbidden,
    PaymentInvalid,
    PaymentNotFound,
    PaymentNotTransfer,
    PaymentOrderCancelled,
    PaymentRefundNotAllowed,
    PaymentRefundTooLarge,
    PaymentVoidNotAllowed,
)
from app.core.payments.ports import PaymentRepo
from app.core.timezone import STORE_TIME_ZONE

MONEY_MAX = 2**53 - 1
NOTE_MIN = 5
NOTE_MAX = 500
CASHIERS = frozenset({Actor.OPERATOR, Actor.ADMIN})
REFUND_METHODS = frozenset(
    {
        PaymentMethod.CASH.value,
        PaymentMethod.TRANSFER.value,
        PaymentMethod.CLICK.value,
        PaymentMethod.PAYME.value,
    }
)


def clean_text(value: str | None, field: str, minimum: int = 0) -> str | None:
    text = " ".join(value.split()) if value else ""
    if len(text) > NOTE_MAX:
        raise PaymentInvalid(fields={field: "length"})
    if minimum and len(text) < minimum:
        return None
    return text or None


def optional_note(value: str | None, field: str) -> str | None:
    text = clean_text(value, field)
    if text is not None and len(text) < NOTE_MIN:
        raise PaymentInvalid(fields={field: "length"})
    return text


def valid_money(value: object, field: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= MONEY_MAX:
        raise PaymentInvalid(fields={field: "invalid"})
    return value


def day_bounds(day: date) -> tuple[datetime, datetime]:
    low = datetime.combine(day, time.min, STORE_TIME_ZONE)
    return low, datetime.combine(day + timedelta(days=1), time.min, STORE_TIME_ZONE)


def payment_record(payment: Payment) -> dict[str, object]:
    return {
        "order_id": payment.order_id,
        "method": payment.method,
        "amount": payment.amount,
        "status": payment.status,
        "delivery_id": payment.delivery_id,
        "note": payment.note,
        "void_reason": payment.void_reason,
    }


def handover_record(handover: CashHandover) -> dict[str, object]:
    return {
        "courier_id": handover.courier_id,
        "day": handover.day.isoformat(),
        "expected": handover.expected,
        "collected": handover.collected,
        "received": handover.received,
        "difference": handover.difference,
        "note": handover.note,
    }


@dataclass
class PaymentService:
    repo: PaymentRepo
    orders: OrderAdminRepo
    audit: AuditService
    clock: Clock

    def cashier(self, actor: OrderActor) -> None:
        if not actor.actors & CASHIERS:
            raise PaymentForbidden()

    def today(self) -> date:
        return self.clock.now().astimezone(STORE_TIME_ZONE).date()

    async def mark_transfer_received(
        self, order_id: str, amount: int, note: str | None, actor: OrderActor
    ) -> PaymentView:
        self.cashier(actor)
        value = valid_money(amount, "amount", 1)
        text = clean_text(note, "note")
        order = await self.orders.lock(actor.store_id, order_id)
        if order is None:
            raise OrderNotFound()
        if order.payment_method != PaymentMethod.TRANSFER.value:
            raise PaymentNotTransfer()
        if order.status == OrderStatus.CANCELLED.value:
            raise PaymentOrderCancelled()
        due = amount_due(order.total, order.amount_paid)
        if due == 0:
            raise PaymentAlreadyPaid()
        if value != due and clean_text(note, "note", NOTE_MIN) is None:
            raise PaymentAmountMismatch(
                fields={"amount": "differs_from_amount_due", "amount_due": str(due)}
            )
        payment = Payment(
            new_id(),
            actor.store_id,
            order.id,
            PaymentMethod.TRANSFER.value,
            value,
            PaymentState.RECEIVED.value,
            actor.user_id,
            self.clock.now(),
            note=text,
        )
        await self.receive(payment, order, actor)
        return await self.view(payment)

    async def record_cash(
        self,
        order: Order,
        delivery_id: str,
        amount: int,
        actor: OrderActor,
        note: str | None = None,
    ) -> Payment | None:
        if amount <= 0:
            return None
        payment = Payment(
            new_id(),
            order.store_id,
            order.id,
            PaymentMethod.CASH.value,
            amount,
            PaymentState.RECEIVED.value,
            actor.user_id,
            self.clock.now(),
            delivery_id=delivery_id,
            note=note,
        )
        await self.receive(payment, order, actor)
        return payment

    async def record_click(self, order: Order, amount: int, click_trans_id: int) -> Payment:
        payment = Payment(
            new_id(),
            order.store_id,
            order.id,
            PaymentMethod.CLICK.value,
            amount,
            PaymentState.RECEIVED.value,
            None,
            self.clock.now(),
            note=f"Click {click_trans_id}",
        )
        await self.receive(payment, order, OrderActor(order.store_id, None, frozenset()))
        return payment

    async def record_payme(self, order: Order, amount: int, payme_id: str) -> Payment:
        payment = Payment(
            new_id(),
            order.store_id,
            order.id,
            PaymentMethod.PAYME.value,
            amount,
            PaymentState.RECEIVED.value,
            None,
            self.clock.now(),
            note=f"Payme {payme_id}",
        )
        await self.receive(payment, order, OrderActor(order.store_id, None, frozenset()))
        return payment

    async def record_payme_refund(self, order: Order, amount: int, payme_id: str) -> Payment:
        refund = Payment(
            new_id(),
            order.store_id,
            order.id,
            PaymentMethod.PAYME.value,
            amount,
            PaymentState.RECEIVED.value,
            None,
            self.clock.now(),
            note=f"Payme {payme_id}",
            kind=PaymentKind.REFUND.value,
        )
        await self.repo.add(refund)
        status = await self.resummarise(order)
        await self.audit.record(
            "payment.refunded",
            "payment",
            refund.id,
            {"amount_paid": order.amount_paid},
            {**payment_record(refund), "kind": refund.kind, "payment_status": status},
            store_id=order.store_id,
            actor_id=None,
        )
        return refund

    async def record_refund(
        self, order_id: str, amount: int, method: str, note: str | None, actor: OrderActor
    ) -> PaymentView:
        self.cashier(actor)
        value = valid_money(amount, "amount", 1)
        if method not in REFUND_METHODS:
            raise PaymentInvalid(fields={"method": "invalid"})
        text = clean_text(note, "note")
        order = await self.orders.lock(actor.store_id, order_id)
        if order is None:
            raise OrderNotFound()
        due = refund_due(order.status, order.amount_paid)
        if due == 0:
            raise PaymentRefundNotAllowed()
        if value > due:
            raise PaymentRefundTooLarge(fields={"amount": "too_large", "refund_due": str(due)})
        refund = Payment(
            new_id(),
            actor.store_id,
            order.id,
            method,
            value,
            PaymentState.RECEIVED.value,
            actor.user_id,
            self.clock.now(),
            note=text,
            kind=PaymentKind.REFUND.value,
        )
        await self.repo.add(refund)
        status = await self.resummarise(order)
        await self.audit.record(
            "payment.refunded",
            "payment",
            refund.id,
            {"amount_paid": order.amount_paid, "refund_due": due},
            {**payment_record(refund), "kind": refund.kind, "payment_status": status},
            store_id=actor.store_id,
            actor_id=actor.user_id,
        )
        return await self.view(refund)

    async def receive(self, payment: Payment, order: Order, actor: OrderActor) -> None:
        await self.repo.add(payment)
        status = await self.resummarise(order)
        await self.audit.record(
            "payment.received",
            "payment",
            payment.id,
            {"payment_status": order.payment_status, "amount_paid": order.amount_paid},
            {**payment_record(payment), "payment_status": status},
            store_id=order.store_id,
            actor_id=actor.user_id,
        )

    async def resummarise(self, order: Order) -> str:
        paid = await self.repo.received_total(order.store_id, order.id)
        status = payment_status_for(order.total, paid)
        await self.repo.set_paid(order.store_id, order.id, paid, status)
        return status

    async def void_payment(self, payment_id: str, reason: str, actor: OrderActor) -> PaymentView:
        self.cashier(actor)
        text = clean_text(reason, "reason", NOTE_MIN)
        if text is None:
            raise PaymentInvalid(fields={"reason": "length"})
        found = await self.repo.get(actor.store_id, payment_id)
        if found is None:
            raise PaymentNotFound()
        order = await self.orders.lock(actor.store_id, found.order_id)
        payment = await self.repo.get(actor.store_id, payment_id)
        if order is None or payment is None:
            raise PaymentNotFound()
        if payment.status != PaymentState.RECEIVED.value:
            raise PaymentAlreadyVoided()
        if payment.method != PaymentMethod.TRANSFER.value:
            raise PaymentVoidNotAllowed()
        before = payment_record(payment)
        payment.status = PaymentState.VOIDED.value
        payment.voided_by = actor.user_id
        payment.voided_at = self.clock.now()
        payment.void_reason = text
        await self.repo.save(payment)
        status = await self.resummarise(order)
        await self.audit.record(
            "payment.voided",
            "payment",
            payment.id,
            before,
            {**payment_record(payment), "payment_status": status},
            store_id=actor.store_id,
            actor_id=actor.user_id,
        )
        return await self.view(payment)

    async def for_order(self, order_id: str, actor: OrderActor) -> list[PaymentView]:
        self.cashier(actor)
        return [await self.view(p) for p in await self.repo.for_order(actor.store_id, order_id)]

    async def awaiting_transfers(self, actor: OrderActor) -> list[AwaitingTransfer]:
        self.cashier(actor)
        now = self.clock.now()
        items = []
        for row in await self.repo.awaiting_transfers(actor.store_id):
            customer = await self.orders.person(actor.store_id, row.customer_id)
            items.append(
                AwaitingTransfer(
                    row,
                    customer or PersonRef(row.customer_id, None),
                    max(0, int((now - row.placed_at).total_seconds())),
                )
            )
        return items

    async def cash_report(self, day: date, actor: OrderActor) -> CashReport:
        self.cashier(actor)
        self.not_future(day)
        low, high = day_bounds(day)
        cash = {c.courier_id: c for c in await self.repo.cash_by_courier(actor.store_id, low, high)}
        handovers = {h.courier_id: h for h in await self.repo.handovers(actor.store_id, day)}
        lines = []
        for courier_id in cash.keys() | handovers.keys():
            row = cash.get(courier_id) or CourierCash(courier_id, 0, 0, 0)
            person = await self.orders.person(actor.store_id, courier_id)
            handover = handovers.get(courier_id)
            lines.append(
                CourierCashLine(
                    person or PersonRef(courier_id, None),
                    row.deliveries,
                    row.expected,
                    row.collected,
                    row.collected - row.expected,
                    await self.handover_view(handover, row.collected) if handover else None,
                )
            )
        lines.sort(key=lambda line: ((line.courier.name or "").casefold(), line.courier.id))
        totals = CashTotals(
            sum(line.deliveries for line in lines),
            sum(line.expected for line in lines),
            sum(line.collected for line in lines),
            sum(line.difference for line in lines),
            sum(line.handover.handover.received for line in lines if line.handover),
            sum(1 for line in lines if line.handover),
        )
        return CashReport(day, lines, totals)

    async def confirm_handover(
        self, courier_id: str, day: date, received: int, note: str | None, actor: OrderActor
    ) -> CourierCashLine:
        self.cashier(actor)
        self.not_future(day)
        amount = valid_money(received, "received", 0)
        text = optional_note(note, "note")
        if not await self.repo.is_courier(actor.store_id, courier_id):
            raise CashCourierInvalid(fields={"courier_id": "invalid"})
        await self.repo.lock_handover(actor.store_id, courier_id, day)
        low, high = day_bounds(day)
        rows = await self.repo.cash_by_courier(actor.store_id, low, high)
        cash = next((c for c in rows if c.courier_id == courier_id), None) or CourierCash(
            courier_id, 0, 0, 0
        )
        existing = next(
            (
                h
                for h in await self.repo.handovers(actor.store_id, day)
                if h.courier_id == courier_id
            ),
            None,
        )
        now = self.clock.now()
        if existing is None:
            handover = CashHandover(
                new_id(),
                actor.store_id,
                courier_id,
                day,
                cash.expected,
                cash.collected,
                amount,
                amount - cash.collected,
                actor.user_id,
                now,
                text,
            )
            await self.repo.add_handover(handover)
            before = None
        else:
            if day != self.today():
                raise CashHandoverLocked()
            before = handover_record(existing)
            handover = existing
            handover.expected = cash.expected
            handover.collected = cash.collected
            handover.received = amount
            handover.difference = amount - cash.collected
            handover.confirmed_by = actor.user_id
            handover.confirmed_at = now
            handover.note = text
            await self.repo.save_handover(handover)
        await self.audit.record(
            "cash.handover",
            "cash_handover",
            handover.id,
            before,
            handover_record(handover),
            store_id=actor.store_id,
            actor_id=actor.user_id,
        )
        person = await self.orders.person(actor.store_id, courier_id)
        return CourierCashLine(
            person or PersonRef(courier_id, None),
            cash.deliveries,
            cash.expected,
            cash.collected,
            cash.collected - cash.expected,
            await self.handover_view(handover, cash.collected),
        )

    def not_future(self, day: date) -> None:
        if day > self.today():
            raise CashDayInvalid(fields={"day": "future"})

    async def handover_view(self, handover: CashHandover, collected: int) -> HandoverView:
        person = (
            await self.orders.person(handover.store_id, handover.confirmed_by)
            if handover.confirmed_by
            else None
        )
        return HandoverView(
            handover, person, handover.received - collected, collected != handover.collected
        )

    async def view(self, payment: Payment) -> PaymentView:
        person = (
            await self.orders.person(payment.store_id, payment.received_by)
            if payment.received_by
            else None
        )
        return PaymentView(payment, person)
