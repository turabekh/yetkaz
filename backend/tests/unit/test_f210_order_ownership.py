from datetime import UTC, datetime

import pytest

from app.core.clock import FixedClock
from app.core.orders.errors import OrderNotFound
from app.core.orders.machine import Actor
from app.core.orders.placement import Order
from app.core.orders.status import OrderActor, OrderStatusService


def make_order(customer_id: str) -> Order:
    return Order(
        id="o1",
        store_id="s1",
        number=1001,
        customer_id=customer_id,
        status="awaiting_customer",
        source="catalog",
        substitution_policy="call",
        payment_method="cash",
        payment_status="pending",
        address={},
        delivery_zone_id=None,
        delivery_zone_name=None,
        subtotal=10000,
        delivery_fee=0,
        total=10000,
        note=None,
        client_id="c1",
        placed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


class FakeOrders:
    def __init__(self, order: Order) -> None:
        self.order = order
        self.events: list = []

    async def lock(self, store_id: str, order_id: str) -> Order | None:
        return self.order if order_id == self.order.id else None

    async def set_status(self, store_id: str, order_id: str, status: str) -> None:
        self.order.status = status

    async def add_event(self, event) -> None:
        self.events.append(event)

    async def expire_requests(self, store_id, order_id, at) -> list[str]:
        return []


class FakeJobs:
    def __init__(self) -> None:
        self.queued: list = []

    async def enqueue(self, kind, payload, store_id, run_at=None) -> None:
        self.queued.append((kind, payload))


def service(order: Order) -> tuple[OrderStatusService, FakeOrders, FakeJobs]:
    orders, jobs = FakeOrders(order), FakeJobs()
    return OrderStatusService(orders, None, jobs, None, FixedClock()), orders, jobs


def customer(user_id: str) -> OrderActor:
    return OrderActor("s1", user_id, frozenset({Actor.CUSTOMER}))


async def test_customer_cannot_move_another_customers_order_and_sees_not_found():
    svc, orders, jobs = service(make_order("zara"))
    with pytest.raises(OrderNotFound):
        await svc.transition("o1", "customer_answered", customer("ali"))
    assert orders.order.status == "awaiting_customer"
    assert orders.events == []
    assert jobs.queued == []


async def test_customer_may_move_their_own_order():
    svc, orders, jobs = service(make_order("ali"))
    await svc.transition("o1", "customer_answered", customer("ali"))
    assert orders.order.status == "picking"
    assert [kind for kind, _ in jobs.queued] == ["order.notify"]
