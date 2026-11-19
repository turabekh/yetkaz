import asyncio
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from app.core.fulfilment.errors import (
    PickingActionConflict,
    PickingAlreadyClaimed,
    PickingNotClaimer,
    PickingNotOpen,
    PickingOrderNotFound,
    PickingStockNegative,
)
from app.core.ids import new_id
from app.core.orders.machine import Actor
from app.core.orders.status import OrderActor
from app.infra.accounts import settings_service_factory
from app.infra.db.models import (
    CartItemRow,
    CartRow,
    JobRow,
    OrderRow,
    PickActionRow,
    ProductBarcodeRow,
    ProductRow,
    StockMovementRow,
    UserRow,
)
from app.infra.order_placement import order_status_service_factory
from app.infra.picking import picking_service_factory
from tests.integration.test_f106_stock_ledger_db import level_of
from tests.integration.test_f209_orders_db import adjust, clock, committed, place

build = picking_service_factory(clock)
build_status = order_status_service_factory(clock)
committed = committed


@pytest.fixture
async def pickers(committed):
    unit_of_work, store_id, product, *_ = committed
    ids = [new_id(), new_id()]
    async with unit_of_work() as session:
        for index, user_id in enumerate(ids):
            session.add(
                UserRow(
                    id=user_id,
                    store_id=store_id,
                    username=f"picker{index}-{user_id[-6:]}",
                    password_hash="x",
                    roles=["picker"],
                    full_name="Sam" if index == 0 else "Zara",
                )
            )
        session.add(
            ProductBarcodeRow(id=new_id(), store_id=store_id, product_id=product, code="4780001")
        )
    yield [OrderActor(store_id, i, frozenset({Actor.PICKER})) for i in ids]
    async with unit_of_work() as session:
        await session.execute(delete(PickActionRow).where(PickActionRow.store_id == store_id))
        await session.execute(delete(JobRow).where(JobRow.store_id == store_id))
        await session.execute(
            delete(ProductBarcodeRow).where(ProductBarcodeRow.store_id == store_id)
        )
        await session.execute(
            OrderRow.__table__.update().where(OrderRow.store_id == store_id).values(picker_id=None)
        )


async def run(unit_of_work, method, *args):
    async with unit_of_work() as session:
        return await getattr(build(session), method)(*args)


async def item_of(unit_of_work, order_id, actor):
    view = await run(unit_of_work, "pick_list", order_id, actor)
    return view.lines[0].item.id


async def test_queue_lists_confirmed_orders_oldest_first_and_claim_moves_to_picking(
    committed, pickers
):
    unit_of_work, store_id, product, ali, zara = committed
    async with unit_of_work() as session:
        await adjust(session).adjust(store_id, None, product, "10", "more")
    first = await place(unit_of_work, ali)
    second = await place(unit_of_work, zara)
    sam = pickers[0]
    queue = await run(unit_of_work, "queue", sam)
    assert [e.id for e in queue] == [first, second]
    assert (queue[0].item_count, queue[0].picked_count) == (1, 0)
    view = await run(unit_of_work, "claim", first, sam)
    assert (view.order.status, view.picker.id) == ("picking", sam.user_id)
    mine = await run(unit_of_work, "queue", sam)
    assert {e.id for e in mine} == {first, second}
    other = await run(unit_of_work, "queue", pickers[1])
    assert [e.id for e in other] == [second]


async def test_two_pickers_claiming_at_once_one_wins_the_other_gets_already_claimed(
    committed, pickers
):
    unit_of_work, _, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    results = await asyncio.gather(
        *(run(unit_of_work, "claim", order_id, p) for p in pickers), return_exceptions=True
    )
    wins = [r for r in results if not isinstance(r, Exception)]
    losses = [r for r in results if isinstance(r, PickingAlreadyClaimed)]
    assert (len(wins), len(losses)) == (1, 1), results
    async with unit_of_work() as session:
        row = await session.get(OrderRow, order_id)
        assert (row.picker_id, row.status) == (wins[0].picker.id, "picking")


async def test_pick_sells_and_releases_unpick_restores_and_replay_is_idempotent(committed, pickers):
    unit_of_work, store_id, product, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam, zara = pickers
    await run(unit_of_work, "claim", order_id, sam)
    item_id = await item_of(unit_of_work, order_id, sam)
    with pytest.raises(PickingNotClaimer):
        await run(unit_of_work, "pick", order_id, item_id, str(uuid.uuid4()), zara)
    action = str(uuid.uuid4())
    line = await run(unit_of_work, "pick", order_id, item_id, action, sam)
    again = await run(unit_of_work, "pick", order_id, item_id, action, sam)
    assert line.item.status == again.item.status == "picked"
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("1.000"), Decimal("0.000"))
        sales = await session.scalar(
            select(func.count()).where(
                StockMovementRow.store_id == store_id, StockMovementRow.type == "sale_online"
            )
        )
        assert sales == 1
    await run(unit_of_work, "unpick", order_id, item_id, str(uuid.uuid4()), sam)
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("5.000"), Decimal("4.000"))
    scanned = await run(unit_of_work, "scan", order_id, "4780001", str(uuid.uuid4()), sam)
    assert scanned.item.status == "picked"


async def test_offline_actions_replayed_in_order_end_in_the_last_state(committed, pickers):
    unit_of_work, store_id, product, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam = pickers[0]
    await run(unit_of_work, "claim", order_id, sam)
    item_id = await item_of(unit_of_work, order_id, sam)
    actions = [
        ("pick", str(uuid.uuid4())),
        ("unpick", str(uuid.uuid4())),
        ("pick", str(uuid.uuid4())),
    ]
    for _ in range(2):
        for method, action in actions:
            await run(unit_of_work, method, order_id, item_id, action, sam)
    async with unit_of_work() as session:
        level = await level_of(session, store_id, product)
        assert (level.on_hand, level.reserved) == (Decimal("1.000"), Decimal("0.000"))
        count = await session.scalar(select(func.count()).where(PickActionRow.order_id == order_id))
        assert count == 3


async def test_cancelled_order_refuses_picks(committed, pickers):
    unit_of_work, store_id, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam = pickers[0]
    await run(unit_of_work, "claim", order_id, sam)
    item_id = await item_of(unit_of_work, order_id, sam)
    async with unit_of_work() as session:
        admin = OrderActor(store_id, None, frozenset({Actor.ADMIN}))
        await build_status(session).transition(order_id, "cancel", admin, "customer left")
    with pytest.raises(PickingNotOpen):
        await run(unit_of_work, "pick", order_id, item_id, str(uuid.uuid4()), sam)


async def movements(session, store_id, product=None):
    query = select(StockMovementRow.type, StockMovementRow.ref_type).where(
        StockMovementRow.store_id == store_id
    )
    if product:
        query = query.where(StockMovementRow.product_id == product)
    return [tuple(row) for row in await session.execute(query)]


async def test_released_order_shows_in_another_pickers_queue_and_can_be_reclaimed(
    committed, pickers
):
    unit_of_work, store_id, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam, zara = pickers
    await run(unit_of_work, "claim", order_id, sam)
    assert order_id not in {e.id for e in await run(unit_of_work, "queue", zara)}
    operator = OrderActor(store_id, None, frozenset({Actor.OPERATOR}))
    await run(unit_of_work, "release", order_id, operator)
    queue = await run(unit_of_work, "queue", zara)
    entry = next(e for e in queue if e.id == order_id)
    assert (entry.status, entry.picker) == ("picking", None)
    view = await run(unit_of_work, "claim", order_id, zara)
    assert (view.order.status, view.picker.id) == ("picking", zara.user_id)
    assert order_id not in {e.id for e in await run(unit_of_work, "queue", sam)}


async def test_cancel_with_one_line_picked_frees_reservations_keeps_the_sale_and_refuses_unpick(
    committed, pickers
):
    unit_of_work, store_id, first, ali, _ = committed
    second = new_id()
    async with unit_of_work() as session:
        session.add(
            ProductRow(
                id=second,
                store_id=store_id,
                name_uz="Non",
                name_ru="Hleb",
                unit="piece",
                step=Decimal("1.000"),
                price=3000,
            )
        )
        await session.flush()
        await adjust(session).adjust(store_id, None, second, "5", "opening")
        cart_id = await session.scalar(select(CartRow.id).where(CartRow.user_id == ali[0]))
        session.add(
            CartItemRow(
                store_id=store_id,
                cart_id=cart_id,
                product_id=second,
                qty=Decimal("2"),
                added_at=clock.now(),
            )
        )
    order_id = await place(unit_of_work, ali)
    sam = pickers[0]
    await run(unit_of_work, "claim", order_id, sam)
    view = await run(unit_of_work, "pick_list", order_id, sam)
    line_a = next(line for line in view.lines if line.item.product_id == first)
    await run(unit_of_work, "pick", order_id, line_a.item.id, str(uuid.uuid4()), sam)
    async with unit_of_work() as session:
        admin = OrderActor(store_id, None, frozenset({Actor.ADMIN}))
        await build_status(session).transition(order_id, "cancel", admin, "customer left")
    async with unit_of_work() as session:
        a = await level_of(session, store_id, first)
        b = await level_of(session, store_id, second)
        assert (a.on_hand, a.reserved) == (Decimal("1.000"), Decimal("0.000"))
        assert (b.on_hand, b.reserved) == (Decimal("5.000"), Decimal("0.000"))
        moved = await movements(session, store_id)
        assert moved.count(("sale_online", "order_item")) == 1
        assert not [m for m in moved if m[0] == "return"]
    with pytest.raises(PickingNotOpen):
        await run(unit_of_work, "unpick", order_id, line_a.item.id, str(uuid.uuid4()), sam)


async def test_unpick_posts_an_adjust_movement_not_a_return(committed, pickers):
    unit_of_work, store_id, product, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam = pickers[0]
    await run(unit_of_work, "claim", order_id, sam)
    item_id = await item_of(unit_of_work, order_id, sam)
    await run(unit_of_work, "pick", order_id, item_id, str(uuid.uuid4()), sam)
    await run(unit_of_work, "unpick", order_id, item_id, str(uuid.uuid4()), sam)
    async with unit_of_work() as session:
        moved = await movements(session, store_id, product)
        assert ("adjust", "order_item_unpick") in moved
        assert not [m for m in moved if m[0] == "return"]


async def test_noop_toggle_records_the_action_with_zero_qty(committed, pickers):
    unit_of_work, _, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam = pickers[0]
    await run(unit_of_work, "claim", order_id, sam)
    item_id = await item_of(unit_of_work, order_id, sam)
    action = str(uuid.uuid4())
    line = await run(unit_of_work, "unpick", order_id, item_id, action, sam)
    assert line.item.status == "pending"
    async with unit_of_work() as session:
        row = await session.scalar(
            select(PickActionRow).where(PickActionRow.client_action_id == action)
        )
        assert row.qty == Decimal("0.000")


async def test_same_action_id_on_two_orders_at_once_gives_action_conflict_not_500(
    committed, pickers
):
    unit_of_work, store_id, product, ali, zara = committed
    async with unit_of_work() as session:
        await adjust(session).adjust(store_id, None, product, "10", "more")
    orders = [await place(unit_of_work, ali), await place(unit_of_work, zara)]
    sam = pickers[0]
    items = []
    for order_id in orders:
        await run(unit_of_work, "claim", order_id, sam)
        items.append(await item_of(unit_of_work, order_id, sam))
    action = str(uuid.uuid4())
    results = await asyncio.gather(
        *(run(unit_of_work, "pick", o, i, action, sam) for o, i in zip(orders, items, strict=True)),
        return_exceptions=True,
    )
    wins = [r for r in results if not isinstance(r, Exception)]
    conflicts = [r for r in results if isinstance(r, PickingActionConflict)]
    assert (len(wins), len(conflicts)) == (1, 1), results
    async with unit_of_work() as session:
        sales = await session.scalar(
            select(func.count()).where(
                StockMovementRow.store_id == store_id, StockMovementRow.type == "sale_online"
            )
        )
        assert sales == 1


async def test_pick_refused_with_stock_negative_when_stock_would_go_below_zero(committed, pickers):
    unit_of_work, store_id, product, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    sam = pickers[0]
    await run(unit_of_work, "claim", order_id, sam)
    item_id = await item_of(unit_of_work, order_id, sam)
    async with unit_of_work() as session:
        await adjust(session).adjust(store_id, None, product, "-5", "damage")
        await settings_service_factory(clock)(session).set(
            "inventory.allow_negative", False, store_id
        )
    with pytest.raises(PickingStockNegative):
        await run(unit_of_work, "pick", order_id, item_id, str(uuid.uuid4()), sam)


async def test_pick_list_of_a_cancelled_order_is_not_found(committed, pickers):
    unit_of_work, store_id, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        admin = OrderActor(store_id, None, frozenset({Actor.ADMIN}))
        await build_status(session).transition(order_id, "cancel", admin, "customer left")
    with pytest.raises(PickingOrderNotFound):
        await run(unit_of_work, "pick_list", order_id, pickers[0])
