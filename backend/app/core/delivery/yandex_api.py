from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from typing import Protocol

from app.core.errors import DomainError

BOOK_JOB = "yandex.book"
POLL_JOB = "yandex.poll"
CANCEL_JOB = "yandex.cancel"
BOOKING_MANUAL = "manual"
BOOKING_API = "api"

PENDING = "pending"
PICKED_UP = "picked_up"
DELIVERED = "delivered"
FAILED_BEFORE_PICKUP = "failed_before_pickup"
FAILED_AFTER_PICKUP = "failed_after_pickup"
NEEDS_ACCEPT = "needs_accept"

_BEFORE_PICKUP = frozenset(
    {
        "new",
        "estimating",
        "accepted",
        "performer_lookup",
        "performer_draft",
        "performer_found",
        "pickup_arrived",
        "ready_for_pickup_confirmation",
    }
)
_PICKED_UP = frozenset(
    {"pickuped", "pay_waiting", "delivery_arrived", "ready_for_delivery_confirmation"}
)
_DELIVERED = frozenset({"delivered", "delivered_finish"})
_RETURN = frozenset(
    {
        "returning",
        "return_arrived",
        "ready_for_return_confirmation",
        "returned",
        "returned_finish",
        "cancelled_with_items_on_hands",
    }
)
_FAILED = frozenset(
    {
        "cancelled",
        "cancelled_with_payment",
        "cancelled_by_taxi",
        "estimating_failed",
        "performer_not_found",
        "failed",
    }
)


class YandexUnavailable(DomainError):
    code = "delivery.yandex_unavailable"
    status = 503
    default_message = "Yandex Delivery is temporarily unavailable."


class YandexRejected(DomainError):
    code = "delivery.yandex_rejected"
    status = 409
    default_message = "Yandex Delivery refused the request."


@dataclass(frozen=True)
class YandexPoint:
    lat: float
    lng: float
    address: str
    name: str
    phone: str
    comment: str | None = None
    email: str | None = None


@dataclass(frozen=True)
class YandexItem:
    title: str
    quantity: int
    cost: int


@dataclass(frozen=True)
class YandexEstimate:
    price: int
    currency: str
    distance_meters: int | None
    eta_minutes: int | None


@dataclass(frozen=True)
class YandexClaim:
    id: str
    status: str
    version: int
    price: int | None = None
    sharing_url: str | None = None
    courier_name: str | None = None


@dataclass(frozen=True)
class YandexCancelInfo:
    state: str
    price: int | None


@dataclass(frozen=True)
class YandexOrder:
    request_id: str
    source: YandexPoint
    destination: YandexPoint
    items: list[YandexItem] = field(default_factory=list)
    taxi_class: str = "courier"
    currency: str = "UZS"
    comment: str | None = None


class YandexClaims(Protocol):
    async def estimate(
        self, source: YandexPoint, destination: YandexPoint, taxi_class: str
    ) -> YandexEstimate: ...

    async def create(self, order: YandexOrder) -> YandexClaim: ...

    async def info(self, claim_id: str) -> YandexClaim: ...

    async def accept(self, claim_id: str, version: int) -> YandexClaim: ...

    async def cancel_info(self, claim_id: str) -> YandexCancelInfo: ...

    async def cancel(self, claim_id: str, version: int, state: str) -> YandexClaim: ...


def money_to_som(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return int(amount.to_integral_value(rounding=ROUND_CEILING))


def map_status(status: str, picked_up: bool) -> str:
    if status == "ready_for_approval":
        return NEEDS_ACCEPT
    if status in _BEFORE_PICKUP:
        return PENDING
    if status in _PICKED_UP:
        return PICKED_UP
    if status in _DELIVERED:
        return DELIVERED
    if status in _RETURN:
        return FAILED_AFTER_PICKUP if picked_up else FAILED_BEFORE_PICKUP
    if status in _FAILED:
        return FAILED_AFTER_PICKUP if picked_up else FAILED_BEFORE_PICKUP
    return PENDING
