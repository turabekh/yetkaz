from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from app.core.orders.status import PersonRef


class PaymentMethod(StrEnum):
    CASH = "cash"
    TRANSFER = "transfer"
    CLICK = "click"
    PAYME = "payme"


class PaymentKind(StrEnum):
    PAYMENT = "payment"
    REFUND = "refund"


class PaymentState(StrEnum):
    RECEIVED = "received"
    VOIDED = "voided"


@dataclass
class Payment:
    id: str
    store_id: str
    order_id: str
    method: str
    amount: int
    status: str
    received_by: str | None
    received_at: datetime
    delivery_id: str | None = None
    note: str | None = None
    voided_by: str | None = None
    voided_at: datetime | None = None
    void_reason: str | None = None
    kind: str = "payment"


@dataclass(frozen=True)
class PaymentView:
    payment: Payment
    received_by: PersonRef | None


@dataclass(frozen=True)
class AwaitingOrder:
    order_id: str
    number: int
    placed_at: datetime
    status: str
    total: int
    customer_id: str
    amount_paid: int = 0


@dataclass(frozen=True)
class AwaitingTransfer:
    order: AwaitingOrder
    customer: PersonRef
    age_seconds: int


@dataclass(frozen=True)
class CourierCash:
    courier_id: str
    deliveries: int
    expected: int
    collected: int


@dataclass
class CashHandover:
    id: str
    store_id: str
    courier_id: str
    day: date
    expected: int
    collected: int
    received: int
    difference: int
    confirmed_by: str | None
    confirmed_at: datetime
    note: str | None = None


@dataclass(frozen=True)
class HandoverView:
    handover: CashHandover
    confirmed_by: PersonRef | None
    difference: int = 0
    stale: bool = False


@dataclass(frozen=True)
class CourierCashLine:
    courier: PersonRef
    deliveries: int
    expected: int
    collected: int
    difference: int
    handover: HandoverView | None


@dataclass(frozen=True)
class CashTotals:
    deliveries: int
    expected: int
    collected: int
    difference: int
    received: int
    handed_in: int


@dataclass(frozen=True)
class CashReport:
    day: date
    lines: list[CourierCashLine]
    totals: CashTotals
