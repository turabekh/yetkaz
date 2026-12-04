import itertools

import pytest

from app.core.accounts.entities import Role
from app.core.orders.errors import (
    OrderIllegalTransition,
    OrderReasonRequired,
    OrderTransitionForbidden,
)
from app.core.orders.machine import (
    Actor,
    OrderEventKind,
    actors_for,
    allowed_events,
    apply,
)
from app.core.orders.placement import OrderStatus

A = Actor
STAFF = {A.OPERATOR, A.ADMIN}
EXPECTED = {
    ("confirmed", "start_picking"): ("picking", {A.PICKER} | STAFF, False),
    ("picking", "ask_customer"): ("awaiting_customer", {A.PICKER, A.SYSTEM} | STAFF, False),
    ("awaiting_customer", "customer_answered"): (
        "picking",
        {A.CUSTOMER, A.SYSTEM} | STAFF,
        False,
    ),
    ("picking", "pack"): ("packed", {A.PICKER} | STAFF, False),
    ("packed", "dispatch"): ("out_for_delivery", {A.COURIER, A.SYSTEM} | STAFF, False),
    ("out_for_delivery", "deliver"): ("delivered", {A.COURIER, A.SYSTEM} | STAFF, False),
    ("out_for_delivery", "fail_delivery"): (
        "delivery_failed",
        {A.COURIER, A.SYSTEM} | STAFF,
        False,
    ),
    ("delivery_failed", "redispatch"): ("out_for_delivery", {A.COURIER, A.SYSTEM} | STAFF, False),
    ("confirmed", "cancel"): ("cancelled", {A.CUSTOMER} | STAFF, False),
    ("picking", "cancel"): ("cancelled", STAFF, True),
    ("awaiting_customer", "cancel"): ("cancelled", STAFF, True),
    ("packed", "cancel"): ("cancelled", STAFF, True),
    ("delivery_failed", "cancel"): ("cancelled", STAFF, True),
}
MATRIX = list(itertools.product(list(OrderStatus), list(OrderEventKind), list(Actor)))


@pytest.mark.parametrize(("status", "event", "actor"), MATRIX)
def test_every_status_event_role_combination_follows_the_table(status, event, actor):
    expected = EXPECTED.get((status.value, event.value))
    if expected is None:
        with pytest.raises(OrderIllegalTransition) as caught:
            apply(status.value, event.value, frozenset({actor}), "because of x")
        assert caught.value.fields == {"from": status.value, "event": event.value}
        return
    to, actors, _ = expected
    if actor not in actors:
        with pytest.raises(OrderTransitionForbidden):
            apply(status.value, event.value, frozenset({actor}), "because of x")
        return
    assert apply(status.value, event.value, frozenset({actor}), "because of x").value == to


@pytest.mark.parametrize(("status", "event"), [k for k, v in EXPECTED.items() if v[2]])
@pytest.mark.parametrize("reason", [None, "", "abc", "   no  ", "x" * 501])
def test_staff_cancel_after_confirmed_needs_a_reason(status, event, reason):
    with pytest.raises(OrderReasonRequired):
        apply(status, event, frozenset({A.OPERATOR}), reason)


def test_cancel_from_confirmed_needs_no_reason():
    assert apply("confirmed", "cancel", frozenset({A.CUSTOMER})) is OrderStatus.CANCELLED


def test_unknown_status_or_event_is_illegal():
    with pytest.raises(OrderIllegalTransition):
        apply("confirmed", "teleport", frozenset({A.ADMIN}))
    with pytest.raises(OrderIllegalTransition):
        apply("lost", "cancel", frozenset({A.ADMIN}))


def test_terminal_statuses_allow_no_events():
    for status in ("delivered", "cancelled"):
        assert allowed_events(status, frozenset(Actor)) == []


def test_allowed_events_reflect_the_callers_roles():
    assert allowed_events("confirmed", frozenset({A.PICKER})) == ["start_picking"]
    assert allowed_events("packed", frozenset({A.OPERATOR})) == ["dispatch", "cancel"]
    assert allowed_events("out_for_delivery", frozenset({A.PICKER})) == []


def test_owner_and_admin_roles_act_as_admin_and_cashier_has_no_actor():
    assert actors_for(frozenset({Role.OWNER})) == frozenset({A.ADMIN})
    assert actors_for(frozenset({Role.ADMIN, Role.PICKER})) == frozenset({A.ADMIN, A.PICKER})
    assert actors_for(frozenset({Role.CASHIER})) == frozenset()
