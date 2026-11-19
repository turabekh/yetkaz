import asyncio
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, select, update

from app.core.errors import DomainError
from app.core.fulfilment.errors import (
    ApprovalNotFound,
    ApprovalNotPending,
    PickingAwaitingCustomer,
    PickingWeightInvalid,
    PickingWeightNotAllowed,
    PickingWeightRequired,
)
from app.core.ids import new_id
from app.core.orders.cart import line_total
from app.core.orders.machine import Actor
from app.core.orders.status import OrderActor
from app.infra.db.models import (
    AuditLogRow,
    CartItemRow,
    CartRow,
    OrderEventRow,
    OrderRow,
    ProductRow,
    StockMovementRow,
    SubstitutionRequestRow,
)
from tests.integration.test_f106_stock_ledger_db import level_of
from tests.integration.test_f209_orders_db import adjust, committed, place
from tests.integration.test_f212_picking_db import pickers, run

committed = committed
pickers = pickers


@pytest.fixture
async def weighed(committed, pickers):
    unit_of_work, store_id, product, _ali, _zara = committed
    async with unit_of_work() as session:
        await session.execute(
            update(ProductRow)
            .where(ProductRow.id == product)
            .values(is_weighed=True, unit="kg", step=Decimal("0.100"), price=10_000)
        )
    yield committed, pickers
    async with unit_of_work() as session:
        await session.execute(
            delete(SubstitutionRequestRow).where(SubstitutionRequestRow.store_id == store_id)
        )


def customer(store_id, who):
    return OrderActor(store_id, who[0], frozenset({Actor.CUSTOMER}))


async def claimed(unit_of_work, who, sam):
    order_id = await place(unit_of_work, who)
    view = await run(unit_of_work, "claim", order_id, sam)
    return order_id, view.lines[0].item


async def weigh(unit_of_work, order_id, item_id, sam, qty):
    return await run(unit_of_work, "pick", order_id, item_id, str(uuid.uuid4()), sam, Decimal(qty))


async def order_row(unit_of_work, order_id):
    async with unit_of_work() as session:
        return await session.get(OrderRow, order_id)


async def test_weight_within_limit_is_picked_at_actual_weight_and_totals_update(weighed):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    assert item.requested_qty == Decimal("4.000")
    before = await order_row(unit_of_work, order_id)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.300")
    assert (line.item.status, line.item.picked_qty, line.item.line_total) == (
        "picked",
        Decimal("4.300"),
        43_000,
    )
    after = await order_row(unit_of_work, order_id)
    assert after.subtotal == 43_000
    assert after.total == 43_000 + before.delivery_fee
    assert after.original_subtotal == before.subtotal == 40_000
    assert after.status == "picking"
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("0.700"), Decimal("0.000"))


async def test_weight_exactly_at_limit_needs_no_approval(weighed):
    (unit_of_work, *_rest), (sam, _) = weighed
    ali = _rest[2]
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.400")
    assert (line.item.status, line.item.line_total) == ("picked", 44_000)
    assert (await order_row(unit_of_work, order_id)).status == "picking"


async def test_weight_rules_required_positive_three_places_and_refused_for_non_weighed(
    weighed,
):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    with pytest.raises(PickingWeightRequired):
        await run(unit_of_work, "pick", order_id, item.id, str(uuid.uuid4()), sam)
    for bad in ("0", "-1.000", "4.3001"):
        with pytest.raises(PickingWeightInvalid):
            await weigh(unit_of_work, order_id, item.id, sam, bad)
    async with unit_of_work() as session:
        await session.execute(
            update(ProductRow).where(ProductRow.id == product).values(is_weighed=False)
        )
        await adjust(session).adjust(store_id, None, product, "10", "more")
    other, piece = await claimed(unit_of_work, weighed[0][4], sam)
    with pytest.raises(PickingWeightNotAllowed):
        await weigh(unit_of_work, other, piece.id, sam, "3.000")


async def test_over_limit_asks_customer_and_approval_picks_at_proposed_weight(weighed):
    (unit_of_work, store_id, product, ali, zara), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    assert (line.item.status, line.item.weight_approval) == ("pending", "pending")
    assert line.item.request.proposed_qty == Decimal("4.800")
    assert line.item.request.proposed_line_total == 48_000
    assert (await order_row(unit_of_work, order_id)).status == "awaiting_customer"
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("5.000"), Decimal("4.000"))
    with pytest.raises(PickingAwaitingCustomer):
        await weigh(unit_of_work, order_id, item.id, sam, "4.100")
    with pytest.raises(ApprovalNotFound):
        await run(
            unit_of_work, "answer", order_id, line.item.request.id, True, customer(store_id, zara)
        )
    await run(unit_of_work, "answer", order_id, line.item.request.id, True, customer(store_id, ali))
    row = await order_row(unit_of_work, order_id)
    assert (row.status, row.subtotal, row.total - row.delivery_fee) == (
        "picking",
        48_000,
        48_000,
    )
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("0.200"), Decimal("0.000"))
        sale = await session.scalar(
            select(StockMovementRow.qty).where(
                StockMovementRow.store_id == store_id, StockMovementRow.type == "sale_online"
            )
        )
        assert sale == Decimal("-4.800")
        events = (
            await session.scalars(
                select(OrderEventRow.event)
                .where(OrderEventRow.order_id == order_id)
                .order_by(OrderEventRow.created_at, OrderEventRow.id)
            )
        ).all()
        assert "ask_customer" in events
        assert "customer_answered" in events
    with pytest.raises(ApprovalNotPending):
        await run(
            unit_of_work, "answer", order_id, line.item.request.id, False, customer(store_id, ali)
        )


async def test_reject_sends_line_back_to_picker_and_order_back_to_picking(weighed):
    (unit_of_work, store_id, _product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    await run(
        unit_of_work, "answer", order_id, line.item.request.id, False, customer(store_id, ali)
    )
    row = await order_row(unit_of_work, order_id)
    assert (row.status, row.subtotal) == ("picking", 40_000)
    view = await run(unit_of_work, "pick_list", order_id, sam)
    assert (view.lines[0].item.status, view.lines[0].item.weight_approval) == (
        "pending",
        "rejected",
    )
    again = await weigh(unit_of_work, order_id, item.id, sam, "4.100")
    assert again.item.status == "picked"


async def test_two_answers_at_once_only_one_applies(weighed):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    me = customer(store_id, ali)
    results = await asyncio.gather(
        run(unit_of_work, "answer", order_id, line.item.request.id, True, me),
        run(unit_of_work, "answer", order_id, line.item.request.id, True, me),
        return_exceptions=True,
    )
    assert sorted(type(r).__name__ for r in results) == ["ApprovalNotPending", "ApprovalRequest"]
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert level.on_hand == Decimal("0.200")


async def test_operator_answers_on_behalf_with_audit(weighed):
    (unit_of_work, store_id, _product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    operator = OrderActor(store_id, sam.user_id, frozenset({Actor.OPERATOR}))
    await run(unit_of_work, "answer", order_id, line.item.request.id, True, operator, "phoned")
    async with unit_of_work() as session:
        audit = await session.scalar(
            select(AuditLogRow).where(
                AuditLogRow.store_id == store_id, AuditLogRow.action == "order.weight_answer"
            )
        )
        assert audit.after["on_behalf"] is True
        assert audit.after["status"] == "approved"
    assert (await order_row(unit_of_work, order_id)).status == "picking"


async def test_unpick_of_weighed_line_returns_weight_and_restores_reservation(weighed):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    await weigh(unit_of_work, order_id, item.id, sam, "4.300")
    line = await run(unit_of_work, "unpick", order_id, item.id, str(uuid.uuid4()), sam)
    assert (line.item.status, line.item.picked_qty, line.item.line_total) == (
        "pending",
        None,
        40_000,
    )
    assert (await order_row(unit_of_work, order_id)).subtotal == 40_000
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("5.000"), Decimal("4.000"))


LINE_TOTALS = [
    (10_000, "4.300", 43_000),
    (3_333, "1.500", 5_000),
    (3_333, "1.235", 4_116),
    (12_345, "0.001", 12),
    (12_345, "0.002", 25),
    (999, "2.150", 2_148),
    (1, "0.500", 1),
    (1, "0.499", 0),
]


def test_weighed_line_totals_round_half_up_to_whole_sum():
    for price, weight, expected in LINE_TOTALS:
        assert line_total(price, Decimal(weight)) == expected, (price, weight)


async def second_line(unit_of_work, store_id, ali, price, qty):
    product_id = new_id()
    async with unit_of_work() as session:
        session.add(
            ProductRow(
                id=product_id,
                store_id=store_id,
                name_uz="Uzum",
                name_ru="Vinograd",
                unit="kg",
                step=Decimal("0.001"),
                price=price,
                is_weighed=True,
            )
        )
        await session.flush()
        await adjust(session).adjust(store_id, None, product_id, "10", "opening")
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


def by_product(view):
    return {line.item.product_id: line.item for line in view.lines}


async def test_two_pending_requests_keep_order_awaiting_until_both_answered_and_totals_follow(
    weighed,
):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    grapes = await second_line(unit_of_work, store_id, ali, 3_333, "1.500")
    order_id = await place(unit_of_work, ali)
    lines = by_product(await run(unit_of_work, "claim", order_id, sam))
    placed_row = await order_row(unit_of_work, order_id)
    assert placed_row.subtotal == placed_row.original_subtotal == 45_000
    first = await weigh(unit_of_work, order_id, lines[product].id, sam, "4.800")
    second = await weigh(unit_of_work, order_id, lines[grapes].id, sam, "1.700")
    assert second.item.request.proposed_line_total == 5_666
    row = await order_row(unit_of_work, order_id)
    assert (row.status, row.subtotal) == ("awaiting_customer", 45_000)
    me = customer(store_id, ali)
    await run(unit_of_work, "answer", order_id, first.item.request.id, True, me)
    row = await order_row(unit_of_work, order_id)
    assert (row.status, row.subtotal) == ("awaiting_customer", 48_000 + 5_000)
    await run(unit_of_work, "answer", order_id, second.item.request.id, False, me)
    row = await order_row(unit_of_work, order_id)
    assert (row.status, row.subtotal) == ("picking", 48_000 + 5_000)
    await weigh(unit_of_work, order_id, lines[grapes].id, sam, "1.235")
    row = await order_row(unit_of_work, order_id)
    assert row.subtotal == 48_000 + 4_116
    assert row.total == row.subtotal + placed_row.delivery_fee
    assert row.original_subtotal == 45_000
    async with unit_of_work() as session:
        events = (
            await session.scalars(
                select(OrderEventRow.event).where(OrderEventRow.order_id == order_id)
            )
        ).all()
        assert events.count("ask_customer") == 1
        assert events.count("customer_answered") == 1


async def test_approve_racing_unpick_of_the_same_line_leaves_stock_matching_the_line(weighed):
    (unit_of_work, store_id, product, ali, _), (sam, _) = weighed
    order_id, item = await claimed(unit_of_work, ali, sam)
    line = await weigh(unit_of_work, order_id, item.id, sam, "4.800")
    results = await asyncio.gather(
        run(unit_of_work, "answer", order_id, line.item.request.id, True, customer(store_id, ali)),
        run(unit_of_work, "unpick", order_id, item.id, str(uuid.uuid4()), sam),
        return_exceptions=True,
    )
    assert not any(isinstance(r, Exception) and not isinstance(r, DomainError) for r in results)
    assert not isinstance(results[0], Exception)
    view = await run(unit_of_work, "pick_list", order_id, sam)
    final = view.lines[0].item
    row = await order_row(unit_of_work, order_id)
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
    if final.status == "picked":
        assert (final.picked_qty, final.line_total, row.subtotal) == (
            Decimal("4.800"),
            48_000,
            48_000,
        )
        assert (level.on_hand, level.reserved) == (Decimal("0.200"), Decimal("0.000"))
    else:
        assert (final.status, final.picked_qty, row.subtotal) == ("pending", None, 40_000)
        assert (level.on_hand, level.reserved) == (Decimal("5.000"), Decimal("4.000"))
    assert row.status == "picking"
