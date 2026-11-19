import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.core.ids import new_id
from app.core.orders.errors import OrderCannotCancel, OrderIllegalTransition, OrderNotFound
from app.core.orders.machine import Actor
from app.core.orders.payment_due import amount_due, refund_due
from app.core.orders.placement import OrderStatus
from app.core.orders.status import RETURN_REF, OrderActor
from app.core.payments.errors import PaymentRefundNotAllowed, PaymentRefundTooLarge
from app.infra.db.models import (
    AuditLogRow,
    CartItemRow,
    CartRow,
    DeliveryRow,
    JobRow,
    OrderItemRow,
    OrderRow,
    PaymentRow,
    PickActionRow,
    ProductRow,
    StockMovementRow,
    SubstitutionRequestRow,
)
from app.infra.db.repos.orders import SqlOrderAdminRepo
from tests.integration.test_f106_stock_ledger_db import level_of
from tests.integration.test_f209_orders_db import adjust, committed, place
from tests.integration.test_f212_picking_db import build as build_picking
from tests.integration.test_f216_courier_flow_db import build_status, crew
from tests.integration.test_f216_courier_flow_db import run as deliver
from tests.integration.test_f217_payments_db import as_transfer, due, pay

committed = committed
crew = crew


@pytest.fixture
async def shop(committed, crew):
    unit_of_work, store_id, *_ = committed
    yield committed, crew
    async with unit_of_work() as session:
        await session.execute(delete(PaymentRow).where(PaymentRow.store_id == store_id))
        await session.execute(delete(PickActionRow).where(PickActionRow.store_id == store_id))
        await session.execute(delete(JobRow).where(JobRow.store_id == store_id))
        await session.execute(
            OrderRow.__table__.update()
            .where(OrderRow.store_id == store_id)
            .values(picker_id=None, cancelled_by=None)
        )


def customer(store_id, ali):
    return OrderActor(store_id, ali[0], frozenset({Actor.CUSTOMER}))


async def status(unit_of_work, method, *args):
    async with unit_of_work() as session:
        return await getattr(build_status(session), method)(*args)


async def picked(unit_of_work, order_id, oper):
    async with unit_of_work() as session:
        view = await build_picking(session).claim(order_id, oper)
    item_id = view.lines[0].item.id
    async with unit_of_work() as session:
        await build_picking(session).pick(order_id, item_id, str(uuid.uuid4()), oper)
    return item_id


async def stock(unit_of_work, store_id, product):
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        return level.on_hand, level.reserved


async def returns(unit_of_work, store_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(StockMovementRow).where(
                    StockMovementRow.store_id == store_id, StockMovementRow.ref_type == RETURN_REF
                )
            )
        )


async def order_of(unit_of_work, store_id, order_id):
    async with unit_of_work() as session:
        return await SqlOrderAdminRepo(session).get(store_id, order_id)


async def test_customer_cancel_from_confirmed_releases_reservation_without_movements(shop):
    (unit_of_work, store_id, product, ali, _), _ = shop
    order_id = await place(unit_of_work, ali)
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("4.000"))
    await status(
        unit_of_work, "customer_cancel", order_id, customer(store_id, ali), "  Fikrim  ozgardi "
    )
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    assert await returns(unit_of_work, store_id) == []
    order = await order_of(unit_of_work, store_id, order_id)
    assert (order.status, order.cancel_reason, order.cancelled_by) == (
        "cancelled",
        "Fikrim ozgardi",
        ali[0],
    )
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == "order.notify")
            )
        )
    assert {j.payload["order_id"] for j in jobs} == {order_id}
    assert len(jobs) == 2


async def test_customer_cancel_is_refused_once_picking_started_and_nothing_changes(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        await build_picking(session).claim(order_id, crew["oper"])
    with pytest.raises(OrderCannotCancel) as caught:
        await status(unit_of_work, "customer_cancel", order_id, customer(store_id, ali), None)
    assert caught.value.fields == {"status": "picking"}
    assert (await order_of(unit_of_work, store_id, order_id)).status == "picking"
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("4.000"))


async def test_customer_cannot_cancel_another_customers_order(shop):
    (unit_of_work, store_id, _, ali, zara), _ = shop
    order_id = await place(unit_of_work, ali)
    with pytest.raises(OrderNotFound):
        await status(unit_of_work, "customer_cancel", order_id, customer(store_id, zara), None)
    assert (await order_of(unit_of_work, store_id, order_id)).status == "confirmed"


async def test_operator_cancel_of_picked_order_returns_picked_goods_once(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    item_id = await picked(unit_of_work, order_id, crew["oper"])
    assert await stock(unit_of_work, store_id, product) == (Decimal("1.000"), Decimal("0.000"))
    await status(unit_of_work, "transition", order_id, "cancel", crew["oper"], "Mijoz rad etdi")
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    moves = await returns(unit_of_work, store_id)
    assert [(m.qty, m.type, m.ref_id) for m in moves] == [(Decimal("4.000"), "return", item_id)]
    order = await order_of(unit_of_work, store_id, order_id)
    assert order.items[0].returned_qty == Decimal("4.000")
    assert order.cancel_reason == "Mijoz rad etdi"
    with pytest.raises(OrderIllegalTransition):
        await status(
            unit_of_work, "override", order_id, OrderStatus.CANCELLED, "Again please", crew["oper"]
        )
    assert len(await returns(unit_of_work, store_id)) == 1
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))


async def test_override_to_cancelled_returns_goods_and_keeps_staff_note_private(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    await picked(unit_of_work, order_id, crew["oper"])
    await status(
        unit_of_work, "override", order_id, OrderStatus.CANCELLED, "Internal mixup", crew["oper"]
    )
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    order = await order_of(unit_of_work, store_id, order_id)
    assert (order.status, order.cancel_reason) == ("cancelled", None)


async def test_cancel_from_delivery_failed_returns_all_picked_goods(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    await picked(unit_of_work, order_id, crew["oper"])
    await status(
        unit_of_work,
        "override",
        order_id,
        OrderStatus.DELIVERY_FAILED,
        "Courier could not reach",
        crew["oper"],
    )
    assert await stock(unit_of_work, store_id, product) == (Decimal("1.000"), Decimal("0.000"))
    await status(unit_of_work, "transition", order_id, "cancel", crew["oper"], "Javob bermadi")
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    assert sum(m.qty for m in await returns(unit_of_work, store_id)) == Decimal("4.000")


async def test_cancelled_paid_transfer_shows_refund_due_equal_to_amount_paid(shop):
    (unit_of_work, store_id, _, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    await as_transfer(unit_of_work, order_id)
    async with unit_of_work() as session:
        await pay(session).mark_transfer_received(
            order_id, await due(unit_of_work, order_id), None, crew["oper"]
        )
    await status(unit_of_work, "transition", order_id, "cancel", crew["oper"], None)
    order = await order_of(unit_of_work, store_id, order_id)
    assert order.amount_paid > 0
    assert refund_due(order.status, order.amount_paid) == order.amount_paid
    assert refund_due("delivered", order.amount_paid) == 0


async def test_returned_qty_above_picked_is_rejected_by_the_database(shop):
    (unit_of_work, _, _, ali, _), _ = shop
    order_id = await place(unit_of_work, ali)
    with pytest.raises(IntegrityError):
        async with unit_of_work() as session:
            await session.execute(
                OrderItemRow.__table__.update()
                .where(OrderItemRow.order_id == order_id)
                .values(returned_qty=Decimal("1.000"))
            )


async def test_cancel_after_best_match_substitute_returns_only_the_substitute_line(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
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
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        (await session.get(OrderRow, order_id)).substitution_policy = "best_match"
    async with unit_of_work() as session:
        view = await build_picking(session).claim(order_id, crew["oper"])
    original_id = view.lines[0].item.id
    async with unit_of_work() as session:
        await build_picking(session).propose_substitute(
            order_id, original_id, substitute, Decimal("2"), str(uuid.uuid4()), crew["oper"]
        )
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, substitute) == (Decimal("8.000"), Decimal("0.000"))
    await status(unit_of_work, "transition", order_id, "cancel", crew["oper"], "Mijoz rad etdi")
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, substitute) == (Decimal("10.000"), Decimal("0.000"))
    order = await order_of(unit_of_work, store_id, order_id)
    lines = {i.id: i for i in order.items}
    added = next(i for i in order.items if i.id != original_id)
    assert (lines[original_id].status, lines[original_id].returned_qty) == (
        "substituted",
        Decimal("0.000"),
    )
    assert added.returned_qty == Decimal("2.000")
    moves = await returns(unit_of_work, store_id)
    assert [(m.product_id, m.qty, m.ref_id) for m in moves] == [
        (substitute, Decimal("2.000"), added.id)
    ]


async def test_cancel_after_weighed_pick_returns_the_actual_weight(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    async with unit_of_work() as session:
        await session.execute(
            update(ProductRow)
            .where(ProductRow.id == product)
            .values(is_weighed=True, unit="kg", step=Decimal("0.100"), price=10_000)
        )
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        view = await build_picking(session).claim(order_id, crew["oper"])
    item_id = view.lines[0].item.id
    async with unit_of_work() as session:
        await build_picking(session).pick(
            order_id, item_id, str(uuid.uuid4()), crew["oper"], Decimal("4.150")
        )
    assert await stock(unit_of_work, store_id, product) == (Decimal("0.850"), Decimal("0.000"))
    await status(unit_of_work, "transition", order_id, "cancel", crew["oper"], "Javob bermadi")
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    moves = await returns(unit_of_work, store_id)
    assert [(m.qty, m.type, m.ref_id) for m in moves] == [(Decimal("4.150"), "return", item_id)]
    order = await order_of(unit_of_work, store_id, order_id)
    assert order.items[0].returned_qty == Decimal("4.150")


async def test_override_to_cancelled_from_delivered_keeps_stock_with_the_customer(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    await picked(unit_of_work, order_id, crew["oper"])
    await status(
        unit_of_work, "override", order_id, OrderStatus.DELIVERED, "Handed over", crew["oper"]
    )
    await status(
        unit_of_work, "override", order_id, OrderStatus.CANCELLED, "Customer refused", crew["oper"]
    )
    assert await stock(unit_of_work, store_id, product) == (Decimal("1.000"), Decimal("0.000"))
    assert await returns(unit_of_work, store_id) == []
    order = await order_of(unit_of_work, store_id, order_id)
    assert (order.status, order.items[0].returned_qty) == ("cancelled", Decimal("0.000"))


async def test_override_to_cancelled_from_out_for_delivery_returns_the_goods(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    await picked(unit_of_work, order_id, crew["oper"])
    await status(
        unit_of_work, "override", order_id, OrderStatus.OUT_FOR_DELIVERY, "Gone out", crew["oper"]
    )
    await status(
        unit_of_work, "override", order_id, OrderStatus.CANCELLED, "Courier back", crew["oper"]
    )
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    assert sum(m.qty for m in await returns(unit_of_work, store_id)) == Decimal("4.000")


async def test_pick_unpick_repick_then_cancel_returns_the_repicked_qty_once(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    item_id = await picked(unit_of_work, order_id, crew["oper"])
    async with unit_of_work() as session:
        await build_picking(session).unpick(order_id, item_id, str(uuid.uuid4()), crew["oper"])
    async with unit_of_work() as session:
        await build_picking(session).pick(order_id, item_id, str(uuid.uuid4()), crew["oper"])
    assert await stock(unit_of_work, store_id, product) == (Decimal("1.000"), Decimal("0.000"))
    await status(unit_of_work, "transition", order_id, "cancel", crew["oper"], "Mijoz rad etdi")
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    moves = await returns(unit_of_work, store_id)
    assert [(m.qty, m.ref_id) for m in moves] == [(Decimal("4.000"), item_id)]


async def paid_and_cancelled(shop):
    (unit_of_work, store_id, _, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    await as_transfer(unit_of_work, order_id)
    async with unit_of_work() as session:
        await pay(session).mark_transfer_received(
            order_id, await due(unit_of_work, order_id), None, crew["oper"]
        )
    await status(unit_of_work, "transition", order_id, "cancel", crew["oper"], None)
    return unit_of_work, store_id, order_id, crew


async def test_cancelled_order_has_no_amount_due(shop):
    unit_of_work, store_id, order_id, _ = await paid_and_cancelled(shop)
    order = await order_of(unit_of_work, store_id, order_id)
    assert amount_due(order.total + 1000, order.amount_paid, order.status) == 0
    assert amount_due(1000, 0, "confirmed") == 1000


async def test_recording_refunds_clears_refund_due_and_is_audited(shop):
    unit_of_work, store_id, order_id, crew = await paid_and_cancelled(shop)
    paid = (await order_of(unit_of_work, store_id, order_id)).amount_paid
    async with unit_of_work() as session:
        await pay(session).record_refund(order_id, paid - 100, "cash", "Naqd", crew["oper"])
    order = await order_of(unit_of_work, store_id, order_id)
    assert refund_due(order.status, order.amount_paid) == 100
    with pytest.raises(PaymentRefundTooLarge):
        async with unit_of_work() as session:
            await pay(session).record_refund(order_id, 101, "transfer", None, crew["oper"])
    async with unit_of_work() as session:
        view = await pay(session).record_refund(order_id, 100, "transfer", None, crew["oper"])
    assert view.payment.kind == "refund"
    order = await order_of(unit_of_work, store_id, order_id)
    assert (order.amount_paid, refund_due(order.status, order.amount_paid)) == (0, 0)
    with pytest.raises(PaymentRefundNotAllowed):
        async with unit_of_work() as session:
            await pay(session).record_refund(order_id, 1, "cash", None, crew["oper"])
    async with unit_of_work() as session:
        actions = list(
            await session.scalars(
                select(AuditLogRow.action).where(AuditLogRow.entity_id == view.payment.id)
            )
        )
    assert actions == ["payment.refunded"]


async def test_refund_is_refused_for_an_order_that_is_not_cancelled(shop):
    (unit_of_work, _, _, ali, _), crew = shop
    order_id = await place(unit_of_work, ali)
    with pytest.raises(PaymentRefundNotAllowed):
        async with unit_of_work() as session:
            await pay(session).record_refund(order_id, 1, "cash", None, crew["oper"])


async def cart_line(unit_of_work, store_id, ali, name, qty, stock="10"):
    product_id = new_id()
    async with unit_of_work() as session:
        session.add(
            ProductRow(
                id=product_id,
                store_id=store_id,
                name_uz=name,
                name_ru=name,
                unit="piece",
                step=Decimal("1.000"),
                price=2000,
            )
        )
        await session.flush()
        await adjust(session).adjust(store_id, None, product_id, stock, "opening")
        if qty is not None:
            cart_id = await session.scalar(select(CartRow.id).where(CartRow.user_id == ali[0]))
            session.add(
                CartItemRow(
                    store_id=store_id,
                    cart_id=cart_id,
                    product_id=product_id,
                    qty=Decimal(qty),
                    added_at=datetime.now(UTC),
                )
            )
    return product_id


async def picking(unit_of_work, method, *args):
    async with unit_of_work() as session:
        return await getattr(build_picking(session), method)(*args)


async def test_cancel_from_awaiting_customer_expires_requests_and_returns_only_the_picked_line(
    shop,
):
    (unit_of_work, store_id, product, ali, _), crew = shop
    oper = crew["oper"]
    async with unit_of_work() as session:
        await session.execute(
            update(ProductRow)
            .where(ProductRow.id == product)
            .values(is_weighed=True, unit="kg", step=Decimal("0.100"), price=10_000)
        )
    missing = await cart_line(unit_of_work, store_id, ali, "Qatiq", "2")
    ready = await cart_line(unit_of_work, store_id, ali, "Non", "3")
    substitute = await cart_line(unit_of_work, store_id, ali, "Ayran", None)
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        (await session.get(OrderRow, order_id)).substitution_policy = "call_me"
    view = await picking(unit_of_work, "claim", order_id, oper)
    lines = {line.item.product_id: line.item.id for line in view.lines}
    await picking(unit_of_work, "pick", order_id, lines[ready], str(uuid.uuid4()), oper)
    heavy = await picking(
        unit_of_work, "pick", order_id, lines[product], str(uuid.uuid4()), oper, Decimal("4.800")
    )
    assert heavy.item.status == "pending"
    swap = await picking(
        unit_of_work,
        "propose_substitute",
        order_id,
        lines[missing],
        substitute,
        Decimal("2"),
        str(uuid.uuid4()),
        oper,
    )
    assert swap.item.request.kind == "substitute"
    assert (await order_of(unit_of_work, store_id, order_id)).status == "awaiting_customer"
    assert await stock(unit_of_work, store_id, ready) == (Decimal("7.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("4.000"))
    assert await stock(unit_of_work, store_id, missing) == (Decimal("10.000"), Decimal("2.000"))
    await status(unit_of_work, "transition", order_id, "cancel", oper, "Mijoz javob bermadi")
    assert await stock(unit_of_work, store_id, ready) == (Decimal("10.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, missing) == (Decimal("10.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, substitute) == (Decimal("10.000"), Decimal("0.000"))
    moves = await returns(unit_of_work, store_id)
    assert [(m.product_id, m.qty, m.ref_id) for m in moves] == [
        (ready, Decimal("3.000"), lines[ready])
    ]
    async with unit_of_work() as session:
        requests = list(
            await session.scalars(
                select(SubstitutionRequestRow.status).where(
                    SubstitutionRequestRow.order_id == order_id
                )
            )
        )
        await session.execute(
            delete(SubstitutionRequestRow).where(SubstitutionRequestRow.store_id == store_id)
        )
    assert requests == ["expired", "expired"]
    order = await order_of(unit_of_work, store_id, order_id)
    assert order.status == "cancelled"
    assert {i.product_id: i.returned_qty for i in order.items} == {
        product: Decimal("0.000"),
        missing: Decimal("0.000"),
        ready: Decimal("3.000"),
    }


async def test_cancel_from_packed_with_courier_assigned_cancels_delivery_and_returns_all(shop):
    (unit_of_work, store_id, product, ali, _), crew = shop
    oper = crew["oper"]
    extra = await cart_line(unit_of_work, store_id, ali, "Non", "3")
    order_id = await place(unit_of_work, ali)
    view = await picking(unit_of_work, "claim", order_id, oper)
    for line in view.lines:
        await picking(unit_of_work, "pick", order_id, line.item.id, str(uuid.uuid4()), oper)
    await status(unit_of_work, "override", order_id, OrderStatus.PACKED, "Packed by test", oper)
    assigned = await deliver(unit_of_work, "assign", order_id, crew["ali"].user_id, oper)
    assert assigned.delivery.status == "assigned"
    assert await stock(unit_of_work, store_id, product) == (Decimal("1.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, extra) == (Decimal("7.000"), Decimal("0.000"))
    await status(unit_of_work, "transition", order_id, "cancel", oper, "Mijoz rad etdi")
    async with unit_of_work() as session:
        delivery = await session.get(DeliveryRow, assigned.delivery.id)
        assert delivery.status == "cancelled"
    assert await stock(unit_of_work, store_id, product) == (Decimal("5.000"), Decimal("0.000"))
    assert await stock(unit_of_work, store_id, extra) == (Decimal("10.000"), Decimal("0.000"))
    moves = await returns(unit_of_work, store_id)
    assert sorted((m.product_id, m.qty) for m in moves) == sorted(
        [(product, Decimal("4.000")), (extra, Decimal("3.000"))]
    )
    order = await order_of(unit_of_work, store_id, order_id)
    assert order.status == "cancelled"
