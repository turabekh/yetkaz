import asyncio

import pytest
from sqlalchemy import delete, select, text

from app.core.delivery.couriers import Delivery
from app.core.delivery.errors import (
    DeliveryAlreadyAssigned,
    DeliveryAlreadyPickedUp,
    DeliveryCashInvalid,
    DeliveryCourierInvalid,
    DeliveryForbidden,
    DeliveryIllegalState,
    DeliveryNotFound,
    DeliveryOrderNotReady,
)
from app.core.ids import new_id
from app.core.jobs.registry import COURIER_CARD, ORDER_NOTIFY
from app.core.orders.machine import Actor
from app.core.orders.placement import OrderStatus
from app.core.orders.status import OrderActor
from app.infra.couriers import delivery_service_factory
from app.infra.db.models import (
    AuditLogRow,
    DeliveryRow,
    JobRow,
    OrderEventRow,
    PaymentRow,
    UserRow,
)
from app.infra.db.repos.couriers import SqlDeliveryRepo
from app.infra.order_placement import order_status_service_factory
from tests.integration.test_f209_orders_db import adjust, clock, committed, place

build = delivery_service_factory(clock)
build_status = order_status_service_factory(clock)
committed = committed


@pytest.fixture
async def crew(committed):
    unit_of_work, store_id, *_ = committed
    ids = {name: new_id() for name in ("oper", "ali", "sam", "zara")}
    async with unit_of_work() as session:
        for name, user_id in ids.items():
            roles = ["operator"] if name == "oper" else ["courier"]
            session.add(
                UserRow(
                    id=user_id,
                    store_id=store_id,
                    username=f"{name}-{user_id[-6:]}",
                    password_hash="x",
                    roles=roles,
                    full_name=name.title(),
                    telegram_id=7001 if name == "ali" else None,
                    active=name != "zara",
                )
            )
    yield {
        "oper": OrderActor(store_id, ids["oper"], frozenset({Actor.OPERATOR})),
        "ali": OrderActor(store_id, ids["ali"], frozenset({Actor.COURIER})),
        "sam": OrderActor(store_id, ids["sam"], frozenset({Actor.COURIER})),
        "zara": ids["zara"],
    }
    async with unit_of_work() as session:
        await session.execute(delete(PaymentRow).where(PaymentRow.store_id == store_id))
        await session.execute(delete(DeliveryRow).where(DeliveryRow.store_id == store_id))
        await session.execute(delete(JobRow).where(JobRow.store_id == store_id))


async def run(unit_of_work, method, *args):
    async with unit_of_work() as session:
        return await getattr(build(session), method)(*args)


async def packed(unit_of_work, customer, oper):
    order_id = await place(unit_of_work, customer)
    async with unit_of_work() as session:
        await build_status(session).override(order_id, OrderStatus.PACKED, "Packed by test", oper)
    return order_id


async def order_status(unit_of_work, order_id):
    async with unit_of_work() as session:
        return (
            await session.execute(text("SELECT status FROM orders WHERE id = :i"), {"i": order_id})
        ).scalar_one()


async def events(unit_of_work, order_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(OrderEventRow.event)
            .where(OrderEventRow.order_id == order_id)
            .order_by(OrderEventRow.created_at, OrderEventRow.id)
        )
        return list(rows)


async def jobs(unit_of_work, store_id, kind):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(JobRow.payload).where(JobRow.store_id == store_id, JobRow.kind == kind)
        )
        return list(rows)


async def test_assign_picked_up_delivered_drives_order_and_records_cash(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    assert (view.delivery.status, view.order.status) == ("assigned", "packed")
    assert view.amount_to_collect == view.order.total > 0
    picked = await run(unit_of_work, "picked_up", view.delivery.id, crew["ali"])
    assert (picked.delivery.status, picked.order.status) == ("picked_up", "out_for_delivery")
    done = await run(unit_of_work, "delivered", view.delivery.id, None, crew["ali"])
    assert (done.delivery.status, done.order.status) == ("delivered", "delivered")
    assert done.delivery.cash_collected == done.delivery.cash_expected == view.order.total
    assert (await events(unit_of_work, order_id))[-2:] == ["dispatch", "deliver"]
    cards = await jobs(unit_of_work, store_id, COURIER_CARD)
    assert sorted(c["status"] for c in cards if c["delivery_id"] == view.delivery.id) == [
        "assigned",
        "delivered",
        "picked_up",
    ]
    notify = await jobs(unit_of_work, store_id, ORDER_NOTIFY)
    assert len([n for n in notify if n["order_id"] == order_id]) >= 3


async def test_cash_short_is_recorded_and_audited_negative_cash_refused(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    await run(unit_of_work, "picked_up", view.delivery.id, crew["ali"])
    with pytest.raises(DeliveryCashInvalid):
        await run(unit_of_work, "delivered", view.delivery.id, -1, crew["ali"])
    assert await order_status(unit_of_work, order_id) == "out_for_delivery"
    short = view.order.total - 1000
    done = await run(unit_of_work, "delivered", view.delivery.id, short, crew["ali"])
    assert (done.delivery.cash_collected, done.delivery.cash_expected) == (short, view.order.total)
    async with unit_of_work() as session:
        audit = await session.scalar(
            select(AuditLogRow).where(
                AuditLogRow.store_id == store_id, AuditLogRow.action == "delivery.delivered"
            )
        )
    assert audit is not None
    assert audit.after["cash_collected"] == short


async def test_problem_fails_delivery_then_reassign_redispatches_and_delivers(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    first = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    await run(unit_of_work, "picked_up", first.delivery.id, crew["ali"])
    failed = await run(
        unit_of_work, "problem", first.delivery.id, "no_answer", " no  one ", crew["ali"]
    )
    assert (failed.delivery.status, failed.order.status) == ("failed", "delivery_failed")
    assert (failed.delivery.problem_reason, failed.delivery.problem_note) == ("no_answer", "no one")
    second = await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    assert (second.delivery.status, second.order.status) == ("assigned", "delivery_failed")
    picked = await run(unit_of_work, "picked_up", second.delivery.id, crew["sam"])
    assert picked.order.status == "out_for_delivery"
    done = await run(unit_of_work, "delivered", second.delivery.id, None, crew["sam"])
    assert done.order.status == "delivered"
    assert (await events(unit_of_work, order_id))[-4:] == [
        "dispatch",
        "fail_delivery",
        "redispatch",
        "deliver",
    ]


async def test_reassign_before_pickup_marks_old_reassigned_and_old_courier_loses_it(
    committed, crew
):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    first = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    second = await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    assert second.order.status == "packed"
    with pytest.raises(DeliveryIllegalState):
        await run(unit_of_work, "picked_up", first.delivery.id, crew["ali"])
    async with unit_of_work() as session:
        row = await session.get(DeliveryRow, first.delivery.id)
        assert row.status == "reassigned"
    picked = await run(unit_of_work, "picked_up", second.delivery.id, crew["sam"])
    with pytest.raises(DeliveryAlreadyPickedUp):
        await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    assert picked.order.status == "out_for_delivery"


async def test_another_courier_gets_not_found_and_nothing_changes(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    with pytest.raises(DeliveryNotFound):
        await run(unit_of_work, "picked_up", view.delivery.id, crew["sam"])
    with pytest.raises(DeliveryNotFound):
        await run(unit_of_work, "get", view.delivery.id, crew["sam"])
    assert await order_status(unit_of_work, order_id) == "packed"
    assert await run(unit_of_work, "mine", crew["sam"]) == []
    assert [v.delivery.id for v in await run(unit_of_work, "mine", crew["ali"])] == [
        view.delivery.id
    ]


async def test_operator_can_act_on_behalf_and_is_audited(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    picked = await run(unit_of_work, "picked_up", view.delivery.id, crew["oper"])
    assert picked.order.status == "out_for_delivery"
    async with unit_of_work() as session:
        actions = set(
            await session.scalars(
                select(AuditLogRow.action).where(AuditLogRow.store_id == store_id)
            )
        )
    assert {"delivery.assign", "delivery.picked_up"} <= actions


async def test_assign_refuses_unpacked_order_inactive_courier_and_courier_actor(committed, crew):
    unit_of_work, store_id, product, customer, other = committed
    async with unit_of_work() as session:
        await adjust(session).adjust(store_id, None, product, "10", "more")
    order_id = await place(unit_of_work, customer)
    with pytest.raises(DeliveryOrderNotReady):
        await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    ready = await packed(unit_of_work, other, crew["oper"])
    for courier in (crew["zara"], crew["oper"].user_id):
        with pytest.raises(DeliveryCourierInvalid):
            await run(unit_of_work, "assign", ready, courier, crew["oper"])
    with pytest.raises(DeliveryForbidden):
        await run(unit_of_work, "assign", ready, crew["sam"].user_id, crew["ali"])
    couriers = await run(unit_of_work, "couriers", crew["oper"])
    assert {(c.name, c.telegram_linked) for c in couriers} == {("Ali", True), ("Sam", False)}


async def test_double_tap_on_picked_up_dispatches_once(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    results = await asyncio.gather(
        *(run(unit_of_work, "picked_up", view.delivery.id, crew["ali"]) for _ in range(2)),
        return_exceptions=True,
    )
    assert all(not isinstance(r, Exception) for r in results), results
    assert (await events(unit_of_work, order_id)).count("dispatch") == 1


async def test_two_operators_assigning_at_once_leave_one_active_delivery(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    results = await asyncio.gather(
        run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"]),
        run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"]),
        return_exceptions=True,
    )
    assert all(not isinstance(r, Exception) for r in results), results
    async with unit_of_work() as session:
        statuses = list(
            await session.scalars(
                select(DeliveryRow.status).where(DeliveryRow.order_id == order_id)
            )
        )
    assert sorted(statuses) == ["assigned", "reassigned"]


async def test_one_active_delivery_per_order_is_a_db_constraint(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    duplicate = Delivery(
        new_id(), store_id, order_id, crew["sam"].user_id, "picked_up", clock.now(), None
    )
    async with unit_of_work() as session:
        with pytest.raises(DeliveryAlreadyAssigned):
            await SqlDeliveryRepo(session).add(duplicate)
        await session.rollback()


async def failed_once(unit_of_work, customer, crew):
    order_id = await packed(unit_of_work, customer, crew["oper"])
    first = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    await run(unit_of_work, "picked_up", first.delivery.id, crew["ali"])
    await run(unit_of_work, "problem", first.delivery.id, "refused", None, crew["ali"])
    return order_id


async def delivery_status(unit_of_work, delivery_id):
    async with unit_of_work() as session:
        return (await session.get(DeliveryRow, delivery_id)).status


async def test_assigning_a_failed_order_keeps_it_failed_until_the_courier_picks_up(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await failed_once(unit_of_work, customer, crew)
    second = await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    assert await order_status(unit_of_work, order_id) == "delivery_failed"
    assert (await events(unit_of_work, order_id))[-1] == "fail_delivery"
    picked = await run(unit_of_work, "picked_up", second.delivery.id, crew["sam"])
    assert picked.order.status == "out_for_delivery"
    assert (await events(unit_of_work, order_id))[-1] == "redispatch"


async def test_reassigned_failed_order_can_still_be_cancelled_before_pickup_and_closes_delivery(
    committed, crew
):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await failed_once(unit_of_work, customer, crew)
    second = await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    async with unit_of_work() as session:
        await build_status(session).transition(order_id, "cancel", crew["oper"], "Customer left")
    assert await order_status(unit_of_work, order_id) == "cancelled"
    assert await delivery_status(unit_of_work, second.delivery.id) == "cancelled"
    cards = await jobs(unit_of_work, store_id, COURIER_CARD)
    assert {"delivery_id": second.delivery.id, "status": "cancelled"} in cards
    with pytest.raises(DeliveryIllegalState):
        await run(unit_of_work, "picked_up", second.delivery.id, crew["sam"])


async def test_override_out_of_delivery_closes_the_active_delivery(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    await run(unit_of_work, "picked_up", view.delivery.id, crew["ali"])
    async with unit_of_work() as session:
        await build_status(session).override(
            order_id, OrderStatus.PICKING, "Repack the order", crew["oper"]
        )
    assert await delivery_status(unit_of_work, view.delivery.id) == "cancelled"


async def test_override_between_packed_and_out_for_delivery_keeps_the_delivery(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    async with unit_of_work() as session:
        await build_status(session).override(
            order_id, OrderStatus.OUT_FOR_DELIVERY, "Left the shop", crew["oper"]
        )
    assert await delivery_status(unit_of_work, view.delivery.id) == "assigned"


async def test_courier_cannot_open_a_delivery_outside_mine(committed, crew):
    unit_of_work, _, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    first = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    with pytest.raises(DeliveryNotFound):
        await run(unit_of_work, "get", first.delivery.id, crew["ali"])
    assert (await run(unit_of_work, "get", first.delivery.id, crew["oper"])).delivery.id
