from datetime import date, datetime

from pydantic import BaseModel

from app.core.orders.payment_due import amount_due
from app.core.orders.status import PersonRef
from app.core.payments.entities import (
    AwaitingTransfer,
    CashReport,
    CourierCashLine,
    HandoverView,
    PaymentView,
)


class PersonOut(BaseModel):
    id: str
    name: str | None


class PaymentOut(BaseModel):
    id: str
    order_id: str
    method: str
    amount: int
    status: str
    received_at: datetime
    received_by: PersonOut | None
    delivery_id: str | None
    note: str | None
    voided_at: datetime | None
    void_reason: str | None
    kind: str = "payment"


class CustomerContactOut(BaseModel):
    id: str
    name: str | None
    phone: str | None


class AwaitingTransferOut(BaseModel):
    order_id: str
    number: int
    placed_at: datetime
    status: str
    total: int
    amount_paid: int
    amount_due: int
    customer: CustomerContactOut
    age_seconds: int


class AwaitingTransferListOut(BaseModel):
    items: list[AwaitingTransferOut]


class HandoverOut(BaseModel):
    id: str
    received: int
    difference: int
    collected_at_confirmation: int
    stale: bool
    note: str | None
    confirmed_at: datetime
    confirmed_by: PersonOut | None


class CourierCashOut(BaseModel):
    courier: PersonOut
    deliveries: int
    expected: int
    collected: int
    difference: int
    handover: HandoverOut | None


class CashTotalsOut(BaseModel):
    deliveries: int
    expected: int
    collected: int
    difference: int
    received: int
    handed_in: int


class CashReportOut(BaseModel):
    day: date
    items: list[CourierCashOut]
    totals: CashTotalsOut


def person_out(person: PersonRef | None) -> PersonOut | None:
    return None if person is None else PersonOut(id=person.id, name=person.name)


def payment_out(view: PaymentView) -> PaymentOut:
    p = view.payment
    return PaymentOut(
        id=p.id,
        order_id=p.order_id,
        method=p.method,
        amount=p.amount,
        status=p.status,
        received_at=p.received_at,
        received_by=person_out(view.received_by),
        delivery_id=p.delivery_id,
        note=p.note,
        voided_at=p.voided_at,
        void_reason=p.void_reason,
        kind=p.kind,
    )


def awaiting_out(item: AwaitingTransfer) -> AwaitingTransferOut:
    o = item.order
    return AwaitingTransferOut(
        order_id=o.order_id,
        number=o.number,
        placed_at=o.placed_at,
        status=o.status,
        total=o.total,
        amount_paid=o.amount_paid,
        amount_due=amount_due(o.total, o.amount_paid, o.status),
        customer=CustomerContactOut(
            id=item.customer.id, name=item.customer.name, phone=item.customer.phone
        ),
        age_seconds=item.age_seconds,
    )


def handover_out(view: HandoverView | None) -> HandoverOut | None:
    if view is None:
        return None
    h = view.handover
    return HandoverOut(
        id=h.id,
        received=h.received,
        difference=view.difference,
        collected_at_confirmation=h.collected,
        stale=view.stale,
        note=h.note,
        confirmed_at=h.confirmed_at,
        confirmed_by=person_out(view.confirmed_by),
    )


def courier_cash_out(line: CourierCashLine) -> CourierCashOut:
    return CourierCashOut(
        courier=PersonOut(id=line.courier.id, name=line.courier.name),
        deliveries=line.deliveries,
        expected=line.expected,
        collected=line.collected,
        difference=line.difference,
        handover=handover_out(line.handover),
    )


def cash_report_out(report: CashReport) -> CashReportOut:
    t = report.totals
    return CashReportOut(
        day=report.day,
        items=[courier_cash_out(line) for line in report.lines],
        totals=CashTotalsOut(
            deliveries=t.deliveries,
            expected=t.expected,
            collected=t.collected,
            difference=t.difference,
            received=t.received,
            handed_in=t.handed_in,
        ),
    )
