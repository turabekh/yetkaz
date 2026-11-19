from decimal import Decimal

from sqlalchemy import func, select, update

from app.core.orders.machine import Actor
from app.core.orders.placement import OrderStatus
from app.core.orders.status import OrderActor
from app.infra.accounts import settings_service_factory
from app.infra.db.models import OrderItemRow, OrderRow, StockMovementRow, SubstitutionRequestRow
from app.infra.db.repos.orders import SqlOrderRepo
from tests.integration.test_f106_stock_ledger_db import level_of
from tests.integration.test_f209_orders_db import clock, place
from tests.integration.test_f212_picking_db import build_status, run
from tests.integration.test_f213_weighed_db import (
    by_product,
    claimed,
    committed,
    customer,
    order_row,
    pickers,
    second_line,
    weigh,
    weighed,
)

committed = committed
pickers = pickers
weighed = weighed


async def requests_of(unit_of_work, order_id):
    async with unit_of_work() as session:
        return (
            await session.scalars(
                select(SubstitutionRequestRow).where(SubstitutionRequestRow.order_id == order_id)
            )
        ).all()


async def item_row(unit_of_work, item_id):
    async with unit_of_work() as session:
        return await session.get(OrderItemRow, item_id)


async def movements(unit_of_work, store_id):
    async with unit_of_work() as session:
        return await session.scalar(
            select(func.count()).where(StockMovementRow.store_id == store_id)
        )


async def set_pct(unit_of_work, store_id, value):
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set(
            "picking.overweight_pct", value, store_id
        )


def staff(store_id, sam, role):
    return OrderActor(store_id, sam.user_id, frozenset({role}))


async def test_cancel_while_awaiting_customer_expires_requests_clears_lines_and_releases_stock(
    weighed,
):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    async with unit_of_work() as session:
        await build_status(session).transition(
            order_id, "cancel", staff(store_id, sam, Actor.OPERATOR), "customer left"
        )
    assert (await order_row(unit_of_work, order_id)).status == "cancelled"
    [request] = await requests_of(unit_of_work, order_id)
    assert request.status == "expired"
    assert request.answered_at is not None
    assert (await item_row(unit_of_work, item.id)).weight_approval is None
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("5.000"), Decimal("0.000"))


async def test_override_awaiting_to_picking_expires_requests_and_line_is_pickable_again(
    weighed,
):
    (unit_of_work, store_id, _product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    async with unit_of_work() as session:
        await build_status(session).override(
            order_id, OrderStatus.PICKING, "customer phoned", staff(store_id, sam, Actor.ADMIN)
        )
    [request] = await requests_of(unit_of_work, order_id)
    assert (request.status, request.answered_at is not None) == ("expired", True)
    row = await item_row(unit_of_work, item.id)
    assert (row.status, row.weight_approval) == ("pending", None)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.100")
    assert line.item.status == "picked"


async def test_reject_moves_no_stock(weighed):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    async with unit_of_work() as session:
        before = await level_of(session, store_id, product)
        before = (before.on_hand, before.reserved)
    count = await movements(unit_of_work, store_id)
    await run(
        unit_of_work, "answer", order_id, line.item.request.id, False, customer(store_id, ali)
    )
    async with unit_of_work() as session:
        after = await level_of(session, store_id, product)
        assert (after.on_hand, after.reserved) == before
    assert await movements(unit_of_work, store_id) == count


async def test_overweight_pct_zero_asks_for_any_overweight(weighed):
    (unit_of_work, store_id, _product, ali, _), (sam, _) = weighed
    await set_pct(unit_of_work, store_id, 0)
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.001")
    assert line.item.weight_approval == "pending"
    assert (await order_row(unit_of_work, order_id)).status == "awaiting_customer"


async def test_overweight_pct_25_accepts_up_to_a_quarter_over_and_pick_list_reports_it(weighed):
    (unit_of_work, store_id, _product, ali, _), (sam, _) = weighed
    await set_pct(unit_of_work, store_id, 25)
    order_id, item = await claimed(unit_of_work, ali, sam)
    assert (await run(unit_of_work, "pick_list", order_id, sam)).overweight_pct == 25
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.900")
    assert (line.item.status, line.item.weight_approval) == ("picked", None)


async def test_queue_keeps_awaiting_orders_claimed_by_me_with_their_status(weighed):
    (unit_of_work, _store_id, _product, ali, _), (sam, zara) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    mine = {entry.id: entry for entry in await run(unit_of_work, "queue", sam)}
    assert mine[order_id].status == "awaiting_customer"
    assert order_id not in {entry.id for entry in await run(unit_of_work, "queue", zara)}


async def test_customer_version_changes_when_a_second_weight_request_is_added(weighed):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    grapes = await second_line(unit_of_work, store_id, ali, 3_333, "1.500")
    order_id = await place(unit_of_work, ali)
    lines = by_product(await run(unit_of_work, "claim", order_id, sam))

    async def version():
        async with unit_of_work() as session:
            found = await SqlOrderRepo(session).status_for_customer(store_id, ali[0], order_id)
            return found[2]

    await weigh(unit_of_work, order_id, lines[product].id, sam, "4.800")
    first = await version()
    await weigh(unit_of_work, order_id, lines[grapes].id, sam, "1.700")
    second = await version()
    assert second != first
    request = (await run(unit_of_work, "pick_list", order_id, sam)).lines
    pending = next(line.item.request for line in request if line.item.product_id == product)
    await run(unit_of_work, "answer", order_id, pending.id, True, customer(store_id, ali))
    assert await version() not in {first, second}


async def test_unclaimed_awaiting_orders_stay_in_the_queue(weighed):
    (unit_of_work, _store_id, _product, ali, _), (sam, zara) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    async with unit_of_work() as session:
        await session.execute(
            update(OrderRow).where(OrderRow.id == order_id).values(picker_id=None)
        )
    entries = {entry.id: entry for entry in await run(unit_of_work, "queue", zara)}
    assert entries[order_id].status == "awaiting_customer"
