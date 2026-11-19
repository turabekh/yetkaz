import asyncio
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from app.core.errors import DomainError
from app.core.fulfilment.errors import (
    PickingLineNotPending,
    PickingQtyInvalid,
    PickingRequestExpired,
    PickingSubstituteInOrder,
    PickingSubstituteUnavailable,
    PickingSubstitutionNotAllowed,
)
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.orders.machine import Actor, OrderStatus
from app.core.orders.status import OrderActor
from app.infra.db.models import (
    JobRow,
    OrderItemRow,
    OrderRow,
    ProductRow,
    StockMovementRow,
    SubstitutionRequestRow,
)
from app.infra.picking import picking_service_factory, substitution_expire_job
from tests.integration.test_f106_stock_ledger_db import level_of
from tests.integration.test_f209_orders_db import adjust, clock, committed, place
from tests.integration.test_f212_picking_db import item_of, pickers, run

committed = committed
pickers = pickers


async def test_marking_a_line_out_releases_its_reservation_and_drops_it_from_totals(
    committed, pickers
):
    unit_of_work, store_id, product, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam = pickers[0]
    await run(unit_of_work, "claim", order_id, sam)
    item_id = await item_of(unit_of_work, order_id, sam)
    action = str(uuid.uuid4())
    line = await run(unit_of_work, "mark_out", order_id, item_id, action, sam)
    again = await run(unit_of_work, "mark_out", order_id, item_id, action, sam)
    assert line.item.status == again.item.status == "out"
    assert line.item.line_total == 0
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert level.reserved == Decimal("0.000")
        order = await session.get(OrderRow, order_id, populate_existing=True)
        assert order.subtotal == 0
        assert order.total == order.delivery_fee
    with pytest.raises(PickingLineNotPending):
        await run(unit_of_work, "mark_out", order_id, item_id, str(uuid.uuid4()), sam)


async def test_no_substitute_policy_refuses_a_substitute(committed, pickers):
    unit_of_work, _, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        row = await session.get(OrderRow, order_id)
        row.substitution_policy = "no_substitute"
    async with unit_of_work() as session:
        order = await session.get(OrderRow, order_id)
        service = picking_service_factory(clock)(session)
        loaded = await service.status.orders.get(order.store_id, order_id)
        with pytest.raises(PickingSubstitutionNotAllowed):
            await service.check_substitution_allowed(loaded)


@pytest.fixture
async def subs(committed, pickers):
    unit_of_work, store_id, _product, _ali, _zara = committed
    substitute = new_id()
    async with unit_of_work() as session:
        session.add(
            ProductRow(
                id=substitute,
                store_id=store_id,
                name_uz="Sut 2,5%",
                name_ru="Moloko 2,5%",
                unit="piece",
                step=Decimal("1.000"),
                price=3000,
            )
        )
        await session.flush()
        await adjust(session).adjust(store_id, None, substitute, "10", "opening")
    yield committed, pickers, substitute
    async with unit_of_work() as session:
        await session.execute(
            delete(SubstitutionRequestRow).where(SubstitutionRequestRow.store_id == store_id)
        )


async def started(unit_of_work, ali, sam, policy):
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        (await session.get(OrderRow, order_id)).substitution_policy = policy
    view = await run(unit_of_work, "claim", order_id, sam)
    return order_id, view.lines[0].item.id


async def propose(unit_of_work, order_id, item_id, substitute, qty, sam, action=None):
    return await run(
        unit_of_work,
        "propose_substitute",
        order_id,
        item_id,
        substitute,
        Decimal(qty),
        action or str(uuid.uuid4()),
        sam,
    )


async def items(unit_of_work, order_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(OrderItemRow)
            .where(OrderItemRow.order_id == order_id)
            .execution_options(populate_existing=True)
        )
        return {row.product_id: row for row in rows}


async def request_of(unit_of_work, order_id):
    async with unit_of_work() as session:
        return await session.scalar(
            select(SubstitutionRequestRow)
            .where(SubstitutionRequestRow.order_id == order_id)
            .execution_options(populate_existing=True)
        )


async def order_of(unit_of_work, order_id):
    async with unit_of_work() as session:
        return await session.get(OrderRow, order_id, populate_existing=True)


def customer(store_id, who):
    return OrderActor(store_id, who[0], frozenset({Actor.CUSTOMER}))


async def expire(unit_of_work, store_id, request_id):
    handler = substitution_expire_job(clock)
    context = JobContext("job", store_id, 1, clock.now(), unit_of_work)
    await handler({"request_id": request_id}, context)


async def assert_applied(unit_of_work, store_id, order_id, product, substitute):
    rows = await items(unit_of_work, order_id)
    original, added = rows[product], rows[substitute]
    assert original.status == "substituted"
    assert original.line_total == 0
    assert added.substitute_for == original.id
    assert added.status == "picked"
    assert added.picked_qty == Decimal("2.000")
    assert added.unit_price == 3000
    assert added.line_total == 6000
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("0.000")
        sub_level = await level_of(session, store_id, substitute)
        assert sub_level.on_hand == Decimal("8.000")
    order = await order_of(unit_of_work, order_id)
    assert order.subtotal == 6000
    assert order.total == 6000 + order.delivery_fee


async def test_best_match_applies_substitute_at_once_releasing_original_and_selling_substitute(
    subs,
):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "best_match")
    action = str(uuid.uuid4())
    line = await propose(unit_of_work, order_id, item_id, substitute, "2", sam, action)
    again = await propose(unit_of_work, order_id, item_id, substitute, "2", sam, action)
    assert line.item.status == again.item.status == "substituted"
    await assert_applied(unit_of_work, store_id, order_id, product, substitute)
    assert (await order_of(unit_of_work, order_id)).status == "picking"
    assert await request_of(unit_of_work, order_id) is None


async def test_call_me_opens_timed_request_moves_order_to_awaiting_and_queues_expiry_job(subs):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    line = await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    assert line.item.status == "pending"
    assert line.item.request.kind == "substitute"
    request = await request_of(unit_of_work, order_id)
    assert request.status == "pending"
    assert request.substitute_product_id == substitute
    assert request.substitute_unit_price == 3000
    assert request.proposed_line_total == 6000
    assert request.expires_at == clock.now() + timedelta(minutes=5)
    assert (await order_of(unit_of_work, order_id)).status == "awaiting_customer"
    async with unit_of_work() as session:
        job = await session.scalar(
            select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == "substitution.expire")
        )
    assert job.payload == {"request_id": request.id}
    assert job.run_at == request.expires_at
    assert job.dedupe_key == f"substitution.expire:{request.id}"
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("4.000")


async def test_customer_approving_a_substitute_applies_it_and_resumes_picking(subs):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    request = await request_of(unit_of_work, order_id)
    answered = await run(
        unit_of_work, "answer", order_id, request.id, True, customer(store_id, ali)
    )
    assert answered.status == "approved"
    await assert_applied(unit_of_work, store_id, order_id, product, substitute)
    assert (await order_of(unit_of_work, order_id)).status == "picking"


async def test_customer_rejecting_a_substitute_marks_the_original_out_and_releases_it(subs):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    request = await request_of(unit_of_work, order_id)
    await run(unit_of_work, "answer", order_id, request.id, False, customer(store_id, ali))
    rows = await items(unit_of_work, order_id)
    assert rows[product].status == "out"
    assert substitute not in rows
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("0.000")
        assert (await level_of(session, store_id, substitute)).on_hand == Decimal("10.000")
    order = await order_of(unit_of_work, order_id)
    assert order.status == "picking"
    assert order.subtotal == 0


async def test_expiry_job_drops_the_line_and_a_second_run_is_a_no_op(subs):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    request = await request_of(unit_of_work, order_id)
    await expire(unit_of_work, store_id, request.id)
    await expire(unit_of_work, store_id, request.id)
    assert (await request_of(unit_of_work, order_id)).status == "expired"
    rows = await items(unit_of_work, order_id)
    assert rows[product].status == "out"
    assert substitute not in rows
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("0.000")
    assert (await order_of(unit_of_work, order_id)).status == "picking"


async def stock_snapshot(unit_of_work, store_id, product_ids):
    async with unit_of_work() as session:
        levels = {}
        for product_id in product_ids:
            level = await level_of(session, store_id, product_id)
            levels[product_id] = (level.on_hand, level.reserved)
        movements = await session.scalar(
            select(func.count())
            .select_from(StockMovementRow)
            .where(StockMovementRow.store_id == store_id)
        )
        return levels, movements


@pytest.mark.parametrize("how", ["transition", "override"])
async def test_expiry_after_cancel_releases_reservations_and_the_job_changes_nothing(subs, how):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    request = await request_of(unit_of_work, order_id)
    admin = OrderActor(store_id, None, frozenset({Actor.ADMIN}))
    async with unit_of_work() as session:
        status = picking_service_factory(clock)(session).status
        if how == "transition":
            await status.transition(order_id, "cancel", admin, "Mijoz bekor qildi")
        else:
            await status.override(order_id, OrderStatus.CANCELLED, "Mijoz bekor qildi", admin)
    assert (await order_of(unit_of_work, order_id)).status == "cancelled"
    assert (await request_of(unit_of_work, order_id)).status == "expired"
    before = await stock_snapshot(unit_of_work, store_id, [product, substitute])
    for _product_id, (_on_hand, reserved) in before[0].items():
        assert reserved == Decimal("0.000")
    await expire(unit_of_work, store_id, request.id)
    assert await stock_snapshot(unit_of_work, store_id, [product, substitute]) == before
    assert (await request_of(unit_of_work, order_id)).status == "expired"
    assert (await order_of(unit_of_work, order_id)).status == "cancelled"


async def test_expiry_racing_an_answer_resolves_once(subs):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    request = await request_of(unit_of_work, order_id)
    results = await asyncio.gather(
        run(unit_of_work, "answer", order_id, request.id, True, customer(store_id, ali)),
        expire(unit_of_work, store_id, request.id),
        return_exceptions=True,
    )
    final = await request_of(unit_of_work, order_id)
    rows = await items(unit_of_work, order_id)
    if final.status == "approved":
        await assert_applied(unit_of_work, store_id, order_id, product, substitute)
    else:
        assert final.status == "expired"
        assert isinstance(results[0], DomainError)
        assert rows[product].status == "out"
        assert substitute not in rows
    assert (await order_of(unit_of_work, order_id)).status == "picking"


async def test_overweight_request_gets_expiry_and_expiring_drops_the_line(subs):
    (unit_of_work, store_id, product, ali, _), pickers_, _substitute = subs
    sam = pickers_[0]
    async with unit_of_work() as session:
        row = await session.get(ProductRow, product)
        row.is_weighed = True
        row.step = Decimal("0.100")
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await run(unit_of_work, "pick", order_id, item_id, str(uuid.uuid4()), sam, Decimal("4.900"))
    request = await request_of(unit_of_work, order_id)
    assert request.kind == "overweight"
    assert request.expires_at == clock.now() + timedelta(minutes=5)
    await expire(unit_of_work, store_id, request.id)
    rows = await items(unit_of_work, order_id)
    assert rows[product].status == "out"
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("0.000")
    assert (await order_of(unit_of_work, order_id)).status == "picking"


async def test_substitute_already_in_order_inactive_or_bad_qty_is_refused(subs):
    (unit_of_work, _store_id, product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "best_match")
    with pytest.raises(PickingSubstituteInOrder):
        await propose(unit_of_work, order_id, item_id, product, "1", sam)
    with pytest.raises(PickingQtyInvalid):
        await propose(unit_of_work, order_id, item_id, substitute, "1.5", sam)
    with pytest.raises(PickingSubstituteUnavailable):
        await propose(unit_of_work, order_id, item_id, new_id(), "1", sam)
    async with unit_of_work() as session:
        (await session.get(ProductRow, substitute)).active = False
    with pytest.raises(PickingSubstituteUnavailable):
        await propose(unit_of_work, order_id, item_id, substitute, "1", sam)
    assert (await items(unit_of_work, order_id))[product].status == "pending"


async def test_two_lines_cannot_propose_the_same_pending_substitute(subs):
    (unit_of_work, store_id, _product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    async with unit_of_work() as session:
        service = picking_service_factory(clock)(session)
        order = await service.status.orders.lock(store_id, order_id)
        with pytest.raises(PickingSubstituteInOrder):
            await service.substitute_product(order, substitute, sam)


async def test_answer_after_expires_at_is_refused(subs):
    (unit_of_work, store_id, _product, ali, _), pickers_, substitute = subs
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    request = await request_of(unit_of_work, order_id)
    async with unit_of_work() as session:
        await session.execute(
            SubstitutionRequestRow.__table__.update()
            .where(SubstitutionRequestRow.id == request.id)
            .values(expires_at=clock.now() - timedelta(seconds=1))
        )
    with pytest.raises(PickingRequestExpired):
        async with unit_of_work() as session:
            await picking_service_factory(clock)(session).answer(
                order_id, request.id, True, customer(store_id, ali)
            )
    assert (await request_of(unit_of_work, order_id)).status == "pending"
