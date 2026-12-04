from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.core.jobs.entities import JobContext
from app.core.jobs.registry import COURIER_CARD, DISPATCH_SWEEP
from app.core.orders.placement import OrderPayment, OrderStatus
from app.infra.couriers import dispatch_auto_job, dispatch_sweep_job
from app.infra.db.models import AuditLogRow, DeliveryRow
from tests.integration.test_f209_orders_db import add_customer, adjust, clock, committed
from tests.integration.test_f216_courier_flow_db import crew, jobs, packed, run
from tests.integration.test_f401_yandex_db import LINK, assign, configure, place_with, yandex_only
from tests.integration.test_f401_yandex_review_db import paid_packed
from tests.integration.test_f402_yandex_api_db import server

committed = committed
crew = crew
server = server


def context(unit_of_work, store_id):
    return JobContext("job", store_id, 1, clock.now(), unit_of_work)


async def shoppers(unit_of_work, store_id, product_id, count):
    async with unit_of_work() as session:
        await adjust(session).adjust(store_id, None, product_id, str(count), "restock")
        return [
            await add_customer(session, store_id, product_id, "1", f"+99890222000{n}")
            for n in range(count)
        ]


async def enable(unit_of_work, store_id, **values):
    await configure(unit_of_work, store_id, dispatch__auto_enabled=True, **values)


async def on_shift(unit_of_work, *user_ids):
    async with unit_of_work() as session:
        for user_id in user_ids:
            await session.execute(
                text("UPDATE users SET courier_on_shift = true WHERE id = :i"), {"i": user_id}
            )


async def packed_ago(unit_of_work, order_id, minutes):
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET packed_at = :t WHERE id = :i"),
            {"t": clock.now() - timedelta(minutes=minutes), "i": order_id},
        )


async def auto(unit_of_work, store_id, order_id):
    await dispatch_auto_job(clock)({"order_id": order_id}, context(unit_of_work, store_id))


async def sweep(unit_of_work, store_id):
    await dispatch_sweep_job(clock)({}, context(unit_of_work, store_id))


async def deliveries_of(unit_of_work, store_id, order_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(DeliveryRow)
            .where(DeliveryRow.store_id == store_id, DeliveryRow.order_id == order_id)
            .order_by(DeliveryRow.assigned_at, DeliveryRow.id)
        )
        return list(rows.all())


async def hold(unit_of_work, order_id):
    async with unit_of_work() as session:
        return (
            await session.execute(
                text("SELECT dispatch_hold FROM orders WHERE id = :i"), {"i": order_id}
            )
        ).scalar_one()


async def assign_audits(unit_of_work, store_id, delivery_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(AuditLogRow.after).where(
                    AuditLogRow.store_id == store_id,
                    AuditLogRow.entity_id == delivery_id,
                    AuditLogRow.action == "delivery.assign",
                )
            )
        )


async def test_auto_job_assigns_the_free_on_shift_courier_queues_card_and_audits_rule_auto(
    committed, crew
):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id)
    await on_shift(unit_of_work, crew["ali"].user_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await auto(unit_of_work, store_id, order_id)
    [delivery] = await deliveries_of(unit_of_work, store_id, order_id)
    assert (delivery.courier_id, delivery.provider, delivery.auto) == (
        crew["ali"].user_id,
        "own",
        True,
    )
    cards = await jobs(unit_of_work, store_id, COURIER_CARD)
    assert any(c["delivery_id"] == delivery.id for c in cards)
    [after] = await assign_audits(unit_of_work, store_id, delivery.id)
    assert after["rule"] == "auto"
    assert await hold(unit_of_work, order_id) is None


async def test_off_shift_courier_is_never_chosen_and_order_holds_no_courier(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await auto(unit_of_work, store_id, order_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []
    assert await hold(unit_of_work, order_id) == "no_courier"


async def test_courier_at_own_max_active_is_not_chosen(committed, crew):
    unit_of_work, store_id, product_id, _, _ = committed
    await enable(unit_of_work, store_id, dispatch__own_max_active=1)
    await on_shift(unit_of_work, crew["ali"].user_id)
    one, two = await shoppers(unit_of_work, store_id, product_id, 2)
    first = await packed(unit_of_work, one, crew["oper"])
    second = await packed(unit_of_work, two, crew["oper"])
    await auto(unit_of_work, store_id, first)
    await auto(unit_of_work, store_id, second)
    assert len(await deliveries_of(unit_of_work, store_id, first)) == 1
    assert await deliveries_of(unit_of_work, store_id, second) == []
    assert await hold(unit_of_work, second) == "no_courier"


async def test_after_a_delivery_ends_the_sweep_assigns_the_next_oldest_waiting_order(
    committed, crew
):
    unit_of_work, store_id, product_id, _, _ = committed
    await enable(unit_of_work, store_id)
    await on_shift(unit_of_work, crew["ali"].user_id)
    one, two, three = await shoppers(unit_of_work, store_id, product_id, 3)
    first = await packed(unit_of_work, one, crew["oper"])
    newer = await packed(unit_of_work, two, crew["oper"])
    older = await packed(unit_of_work, three, crew["oper"])
    await packed_ago(unit_of_work, first, 3)
    await packed_ago(unit_of_work, newer, 1)
    await packed_ago(unit_of_work, older, 2)
    await auto(unit_of_work, store_id, first)
    [delivery] = await deliveries_of(unit_of_work, store_id, first)
    await run(unit_of_work, "picked_up", delivery.id, crew["ali"])
    await run(unit_of_work, "delivered", delivery.id, None, crew["ali"])
    assert await jobs(unit_of_work, store_id, DISPATCH_SWEEP)
    await sweep(unit_of_work, store_id)
    [next_one] = await deliveries_of(unit_of_work, store_id, older)
    assert (next_one.courier_id, next_one.auto) == (crew["ali"].user_id, True)
    assert await deliveries_of(unit_of_work, store_id, newer) == []
    assert await hold(unit_of_work, newer) == "no_courier"


async def test_yandex_only_zone_in_api_mode_with_paid_order_books_yandex_api(
    committed, crew, server
):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id, delivery__yandex_enabled=True, delivery__yandex_mode="api")
    await on_shift(unit_of_work, crew["ali"].user_id)
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    await yandex_only(unit_of_work, store_id)
    await auto(unit_of_work, store_id, order_id)
    [delivery] = await deliveries_of(unit_of_work, store_id, order_id)
    assert (delivery.provider, delivery.booking, delivery.auto, delivery.courier_id) == (
        "yandex",
        "api",
        True,
        None,
    )
    [after] = await assign_audits(unit_of_work, store_id, delivery.id)
    assert after["rule"] == "auto"


async def test_yandex_only_zone_in_manual_mode_holds_yandex_manual(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(
        unit_of_work, store_id, delivery__yandex_enabled=True, delivery__yandex_mode="manual"
    )
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    await yandex_only(unit_of_work, store_id)
    await auto(unit_of_work, store_id, order_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []
    assert await hold(unit_of_work, order_id) == "yandex_manual"


async def test_unpaid_order_without_cod_holds_prepayment(committed, crew, server):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id, delivery__yandex_enabled=True, delivery__yandex_mode="api")
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await yandex_only(unit_of_work, store_id)
    await auto(unit_of_work, store_id, order_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []
    assert await hold(unit_of_work, order_id) == "prepayment"


async def test_yandex_fallback_waits_for_yandex_after_minutes(committed, crew, server):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(
        unit_of_work,
        store_id,
        delivery__yandex_enabled=True,
        delivery__yandex_mode="api",
        dispatch__yandex_after_minutes=10,
    )
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    await packed_ago(unit_of_work, order_id, 9)
    await auto(unit_of_work, store_id, order_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []
    assert await hold(unit_of_work, order_id) == "no_courier"
    await packed_ago(unit_of_work, order_id, 10)
    await auto(unit_of_work, store_id, order_id)
    [delivery] = await deliveries_of(unit_of_work, store_id, order_id)
    assert (delivery.provider, delivery.booking, delivery.auto) == ("yandex", "api", True)
    assert await hold(unit_of_work, order_id) is None


async def test_auto_disabled_does_nothing(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await on_shift(unit_of_work, crew["ali"].user_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await auto(unit_of_work, store_id, order_id)
    await sweep(unit_of_work, store_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []
    assert await hold(unit_of_work, order_id) is None
    assert await jobs(unit_of_work, store_id, DISPATCH_SWEEP) == []


async def test_auto_job_on_order_with_an_active_delivery_is_a_no_op(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id)
    await on_shift(unit_of_work, crew["ali"].user_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    manual = await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    await auto(unit_of_work, store_id, order_id)
    [delivery] = await deliveries_of(unit_of_work, store_id, order_id)
    assert (delivery.id, delivery.courier_id, delivery.auto) == (
        manual.delivery.id,
        crew["sam"].user_id,
        False,
    )


async def test_auto_job_on_an_order_that_is_not_packed_is_a_no_op(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id)
    await on_shift(unit_of_work, crew["ali"].user_id)
    order_id = await place_with(unit_of_work, customer, OrderPayment.CASH)
    await auto(unit_of_work, store_id, order_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []


@pytest.mark.parametrize("target", ["own", "yandex"])
async def test_operator_overrides_an_auto_delivery_and_it_is_audited_as_manual(
    committed, crew, target
):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    await on_shift(unit_of_work, crew["ali"].user_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await auto(unit_of_work, store_id, order_id)
    [auto_delivery] = await deliveries_of(unit_of_work, store_id, order_id)
    assert auto_delivery.auto is True
    if target == "own":
        view = await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    else:
        view = await assign(unit_of_work, order_id, crew["oper"], LINK)
    rows = await deliveries_of(unit_of_work, store_id, order_id)
    by_id = {r.id: r for r in rows}
    assert by_id[auto_delivery.id].status == "reassigned"
    assert by_id[view.delivery.id].auto is False
    assert by_id[view.delivery.id].provider == target
    [after] = await assign_audits(unit_of_work, store_id, view.delivery.id)
    assert after["rule"] == "manual"
    assert view.order.status == OrderStatus.PACKED.value
