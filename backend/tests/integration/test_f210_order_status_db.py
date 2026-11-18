import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from app.core.orders.errors import OrderIllegalTransition
from app.core.orders.machine import Actor
from app.core.orders.status import OrderActor
from app.infra.db.models import JobRow, OrderEventRow, OrderRow
from app.infra.order_placement import order_status_service_factory
from tests.integration.test_f106_stock_ledger_db import level_of
from tests.integration.test_f209_orders_db import clock, committed, place

build_status = order_status_service_factory(clock)
EVENT_OF = {"packed": "pack", "awaiting_customer": "ask_customer", "cancelled": "cancel"}


committed = committed


@pytest.fixture(autouse=True)
async def drop_jobs(committed):
    unit_of_work, store_id, *_ = committed
    yield
    async with unit_of_work() as session:
        await session.execute(delete(JobRow).where(JobRow.store_id == store_id))


async def transition(unit_of_work, store_id, order_id, event, reason=None):
    async with unit_of_work() as session:
        actor = OrderActor(store_id, None, frozenset({Actor.SYSTEM, Actor.OPERATOR}))
        order = await build_status(session).transition(order_id, event, actor, reason)
        return order.status


async def test_two_committed_transitions_at_once_one_wins_the_other_is_illegal(committed):
    unit_of_work, store_id, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    await transition(unit_of_work, store_id, order_id, "start_picking")
    results = await asyncio.gather(
        transition(unit_of_work, store_id, order_id, "pack"),
        transition(unit_of_work, store_id, order_id, "ask_customer"),
        return_exceptions=True,
    )
    wins = [r for r in results if isinstance(r, str)]
    losses = [r for r in results if isinstance(r, OrderIllegalTransition)]
    assert (len(wins), len(losses)) == (1, 1), results
    async with unit_of_work() as session:
        status = await session.scalar(select(OrderRow.status).where(OrderRow.id == order_id))
        assert status == wins[0]
        events = await session.scalars(
            select(OrderEventRow.event).where(OrderEventRow.order_id == order_id)
        )
        assert sorted(events) == sorted(["place", "start_picking", EVENT_OF[status]])
        jobs = await session.scalars(
            select(JobRow.id).where(JobRow.store_id == store_id, JobRow.kind == "order.notify")
        )
        assert len(jobs.all()) == 3


async def test_committed_cancel_releases_the_orders_reservations(committed):
    unit_of_work, store_id, product, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("4.000")
    assert await transition(unit_of_work, store_id, order_id, "cancel") == "cancelled"
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("0.000")
