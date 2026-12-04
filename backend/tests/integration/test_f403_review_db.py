from sqlalchemy import select, text

from app.core.jobs.registry import DISPATCH_AUTO, DISPATCH_SWEEP, HANDLERS
from app.core.messaging.fakes import FakeMessenger
from app.infra.db.models import JobRow
from app.infra.db.repos.couriers import SqlDispatchRepo
from app.infra.worker import schedule_on_start, worker_handlers
from tests.integration.test_f209_orders_db import clock, committed
from tests.integration.test_f216_courier_flow_db import crew, packed, run
from tests.integration.test_f401_yandex_db import configure, yandex_only
from tests.integration.test_f401_yandex_review_db import paid_packed
from tests.integration.test_f402_yandex_api_db import book, server
from tests.integration.test_f403_dispatch_db import (
    auto,
    deliveries_of,
    enable,
    hold,
    on_shift,
    packed_ago,
    sweep,
)

committed = committed
crew = crew
server = server


async def sweeps(unit_of_work, store_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(JobRow).where(
                JobRow.store_id == store_id,
                JobRow.kind == DISPATCH_SWEEP,
                JobRow.status == "queued",
            )
        )
        return sorted((j.dedupe_key, j.run_at) for j in rows.all())


async def drop_sweeps(unit_of_work, store_id):
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM jobs WHERE store_id = :s AND kind = 'dispatch.sweep'"),
            {"s": store_id},
        )


async def test_held_order_books_a_sweep_and_the_sweep_books_yandex_after_the_wait(
    committed, crew, server
):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(
        unit_of_work,
        store_id,
        delivery__yandex_enabled=True,
        delivery__yandex_mode="api",
        dispatch__yandex_after_minutes=10,
    )
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    await drop_sweeps(unit_of_work, store_id)
    await auto(unit_of_work, store_id, order_id)
    assert await hold(unit_of_work, order_id) == "no_courier"
    [(key, run_at)] = await sweeps(unit_of_work, store_id)
    assert key == "dispatch.sweep:next"
    assert (run_at - clock.now()).total_seconds() == 60
    await packed_ago(unit_of_work, order_id, 11)
    await sweep(unit_of_work, store_id)
    [delivery] = await deliveries_of(unit_of_work, store_id, order_id)
    assert (delivery.provider, delivery.booking, delivery.auto) == ("yandex", "api", True)
    assert await hold(unit_of_work, order_id) is None


async def test_yandex_rejecting_an_auto_booking_is_not_rebooked_and_needs_operator(
    committed, crew, server
):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id, delivery__yandex_enabled=True, delivery__yandex_mode="api")
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    await yandex_only(unit_of_work, store_id)
    await auto(unit_of_work, store_id, order_id)
    [booked] = await deliveries_of(unit_of_work, store_id, order_id)
    server.fail_next.append((400, {"code": "bad_request", "message": "no"}))
    await book(unit_of_work, store_id, booked.id, server)
    await sweep(unit_of_work, store_id)
    await auto(unit_of_work, store_id, order_id)
    [only] = await deliveries_of(unit_of_work, store_id, order_id)
    assert (only.id, only.status) == (booked.id, "failed")
    assert await hold(unit_of_work, order_id) == "needs_operator"


async def test_needs_operator_and_error_orders_are_skipped_by_the_sweep(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET dispatch_hold = 'error' WHERE id = :i"), {"i": order_id}
        )
    await on_shift(unit_of_work, crew["ali"].user_id)
    await drop_sweeps(unit_of_work, store_id)
    await sweep(unit_of_work, store_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []
    assert await hold(unit_of_work, order_id) == "error"
    assert await sweeps(unit_of_work, store_id) == []


async def test_failed_auto_assign_stores_hold_error(committed, crew, server):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id, delivery__yandex_enabled=True, delivery__yandex_mode="api")
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    await yandex_only(unit_of_work, store_id)
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET address = address - 'lng' WHERE id = :i"), {"i": order_id}
        )
    await auto(unit_of_work, store_id, order_id)
    assert await deliveries_of(unit_of_work, store_id, order_id) == []
    assert await hold(unit_of_work, order_id) == "error"


async def test_manual_assign_clears_the_hold(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await auto(unit_of_work, store_id, order_id)
    assert await hold(unit_of_work, order_id) == "no_courier"
    await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    assert await hold(unit_of_work, order_id) is None


async def test_auto_disabled_clears_a_stale_hold_on_the_next_run(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await enable(unit_of_work, store_id)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await auto(unit_of_work, store_id, order_id)
    assert await hold(unit_of_work, order_id) == "no_courier"
    await configure(unit_of_work, store_id, dispatch__auto_enabled=False)
    await auto(unit_of_work, store_id, order_id)
    assert await hold(unit_of_work, order_id) is None


def test_worker_wires_real_dispatch_handlers():
    handlers = worker_handlers(clock, FakeMessenger())
    assert handlers[DISPATCH_AUTO] is not HANDLERS[DISPATCH_AUTO]
    assert handlers[DISPATCH_SWEEP] is not HANDLERS[DISPATCH_SWEEP]
    assert handlers[DISPATCH_AUTO].__qualname__.startswith("auto_handler")
    assert handlers[DISPATCH_SWEEP].__qualname__.startswith("sweep_handler")


async def test_worker_start_kicks_the_sweep_only_while_auto_dispatch_is_on(committed):
    unit_of_work, store_id, _, _, _ = committed
    await drop_sweeps(unit_of_work, store_id)
    async with unit_of_work() as session:
        await schedule_on_start(clock)(session, store_id)
    assert await sweeps(unit_of_work, store_id) == []
    await enable(unit_of_work, store_id)
    async with unit_of_work() as session:
        await schedule_on_start(clock)(session, store_id)
    assert [k for k, _ in await sweeps(unit_of_work, store_id)] == ["dispatch.sweep:kick"]


async def test_error_hold_is_not_written_once_an_operator_has_assigned(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    assigned = await packed(unit_of_work, customer, crew["oper"])
    async with unit_of_work() as session:
        await SqlDispatchRepo(session).hold_if_waiting(store_id, assigned, "error")
    assert await hold(unit_of_work, assigned) == "error"
    await run(unit_of_work, "assign", assigned, crew["sam"].user_id, crew["oper"])
    async with unit_of_work() as session:
        await SqlDispatchRepo(session).hold_if_waiting(store_id, assigned, "error")
    assert await hold(unit_of_work, assigned) is None
