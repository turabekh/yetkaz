from dataclasses import dataclass
from enum import StrEnum

from app.core.accounts.entities import Role
from app.core.orders.errors import (
    OrderIllegalTransition,
    OrderReasonRequired,
    OrderTransitionForbidden,
)
from app.core.orders.placement import OrderStatus

REASON_MIN = 5
REASON_MAX = 500
OVERRIDE_EVENT = "override"


class Actor(StrEnum):
    CUSTOMER = "customer"
    PICKER = "picker"
    OPERATOR = "operator"
    COURIER = "courier"
    ADMIN = "admin"
    SYSTEM = "system"


class OrderEventKind(StrEnum):
    START_PICKING = "start_picking"
    ASK_CUSTOMER = "ask_customer"
    CUSTOMER_ANSWERED = "customer_answered"
    PACK = "pack"
    DISPATCH = "dispatch"
    DELIVER = "deliver"
    FAIL_DELIVERY = "fail_delivery"
    REDISPATCH = "redispatch"
    CANCEL = "cancel"


@dataclass(frozen=True)
class Transition:
    to: OrderStatus
    actors: frozenset[Actor]
    reason_required: bool = False


S = OrderStatus
E = OrderEventKind
A = Actor
STAFF_CANCEL = frozenset({A.OPERATOR, A.ADMIN})

TRANSITIONS: dict[tuple[OrderStatus, OrderEventKind], Transition] = {
    (S.CONFIRMED, E.START_PICKING): Transition(
        S.PICKING, frozenset({A.PICKER, A.OPERATOR, A.ADMIN})
    ),
    (S.PICKING, E.ASK_CUSTOMER): Transition(
        S.AWAITING_CUSTOMER, frozenset({A.PICKER, A.OPERATOR, A.ADMIN, A.SYSTEM})
    ),
    (S.AWAITING_CUSTOMER, E.CUSTOMER_ANSWERED): Transition(
        S.PICKING, frozenset({A.CUSTOMER, A.SYSTEM, A.OPERATOR, A.ADMIN})
    ),
    (S.PICKING, E.PACK): Transition(S.PACKED, frozenset({A.PICKER, A.OPERATOR, A.ADMIN})),
    (S.PACKED, E.DISPATCH): Transition(
        S.OUT_FOR_DELIVERY, frozenset({A.OPERATOR, A.COURIER, A.ADMIN, A.SYSTEM})
    ),
    (S.OUT_FOR_DELIVERY, E.DELIVER): Transition(
        S.DELIVERED, frozenset({A.COURIER, A.OPERATOR, A.ADMIN, A.SYSTEM})
    ),
    (S.OUT_FOR_DELIVERY, E.FAIL_DELIVERY): Transition(
        S.DELIVERY_FAILED, frozenset({A.COURIER, A.OPERATOR, A.ADMIN, A.SYSTEM})
    ),
    (S.DELIVERY_FAILED, E.REDISPATCH): Transition(
        S.OUT_FOR_DELIVERY, frozenset({A.OPERATOR, A.COURIER, A.ADMIN, A.SYSTEM})
    ),
    (S.CONFIRMED, E.CANCEL): Transition(S.CANCELLED, frozenset({A.CUSTOMER, A.OPERATOR, A.ADMIN})),
    (S.PICKING, E.CANCEL): Transition(S.CANCELLED, STAFF_CANCEL, True),
    (S.AWAITING_CUSTOMER, E.CANCEL): Transition(S.CANCELLED, STAFF_CANCEL, True),
    (S.PACKED, E.CANCEL): Transition(S.CANCELLED, STAFF_CANCEL, True),
    (S.DELIVERY_FAILED, E.CANCEL): Transition(S.CANCELLED, STAFF_CANCEL, True),
}

ROLE_ACTORS: dict[Role, Actor] = {
    Role.OWNER: A.ADMIN,
    Role.ADMIN: A.ADMIN,
    Role.OPERATOR: A.OPERATOR,
    Role.PICKER: A.PICKER,
    Role.COURIER: A.COURIER,
    Role.CUSTOMER: A.CUSTOMER,
}
OVERRIDE_ACTORS = frozenset({A.OPERATOR, A.ADMIN})


def actors_for(roles: frozenset[Role]) -> frozenset[Actor]:
    return frozenset(ROLE_ACTORS[r] for r in roles if r in ROLE_ACTORS)


def clean_reason(reason: str | None) -> str | None:
    if reason is None:
        return None
    text = " ".join(reason.split())
    return text or None


def valid_reason(reason: str | None) -> str:
    text = clean_reason(reason)
    if text is None or not REASON_MIN <= len(text) <= REASON_MAX:
        raise OrderReasonRequired(fields={"reason": "length"})
    return text


def apply(
    status: str, event: str, actors: frozenset[Actor], reason: str | None = None
) -> OrderStatus:
    try:
        transition = TRANSITIONS[(OrderStatus(status), OrderEventKind(event))]
    except (KeyError, ValueError) as error:
        raise OrderIllegalTransition(fields={"from": status, "event": event}) from error
    if not actors & transition.actors:
        raise OrderTransitionForbidden(fields={"from": status, "event": event})
    if transition.reason_required:
        valid_reason(reason)
    return transition.to


def allowed_events(status: str, actors: frozenset[Actor]) -> list[str]:
    return [
        event.value
        for (source, event), transition in TRANSITIONS.items()
        if source.value == status and actors & transition.actors
    ]
