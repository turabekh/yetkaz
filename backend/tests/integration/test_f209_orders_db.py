import asyncio
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.orders.cart import CartOwner
from app.core.orders.errors import OrderInsufficientStock
from app.core.orders.placement import OrderPayment, PlaceRequest, SubstitutionPolicy
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import (
    AddressRow,
    CartItemRow,
    CartRow,
    DeliveryZoneRow,
    OrderItemRow,
    OrderRow,
    StockReservationRow,
    UserRow,
)
from app.infra.db.repos.carts import SqlCartRepo
from app.infra.inventory import stock_adjustment_service_factory
from app.infra.order_placement import order_placement_service_factory
from tests.integration.test_f106_stock_ledger_db import level_of, seed

clock = FixedClock()
build = order_placement_service_factory(clock)
adjust = stock_adjustment_service_factory(clock)
TABLES = (
    "payments",
    "cash_handovers",
    "order_events",
    "order_items",
    "orders",
    "cart_items",
    "carts",
    "addresses",
    "delivery_zones",
    "stock_reservations",
    "stock_movements",
    "stock_levels",
    "stock_documents",
    "audit_log",
    "config_values",
    "products",
    "users",
)


async def add_customer(session, store_id, product_id, qty, phone):
    user_id = new_id()
    session.add(
        UserRow(id=user_id, store_id=store_id, phone=phone, password_hash="x", roles=["customer"])
    )
    await session.flush()
    address_id = new_id()
    session.add(
        AddressRow(
            id=address_id,
            store_id=store_id,
            user_id=user_id,
            lat=Decimal("40.790000"),
            lng=Decimal("72.344200"),
            landmark="Eski bozor",
            phone=phone,
            is_default=True,
        )
    )
    cart_id = new_id()
    session.add(CartRow(id=cart_id, store_id=store_id, user_id=user_id))
    await session.flush()
    session.add(
        CartItemRow(
            store_id=store_id,
            cart_id=cart_id,
            product_id=product_id,
            qty=Decimal(qty),
            added_at=clock.now(),
        )
    )
    await session.flush()
    return user_id, address_id


@pytest.fixture
async def committed(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    async with unit_of_work() as session:
        store_id, ids = await seed(session, 1)
        await adjust(session).adjust(store_id, None, ids[0], "5", "opening")
        session.add(
            DeliveryZoneRow(
                id=new_id(),
                store_id=store_id,
                name="Markaz",
                centre_lat=Decimal("40.782100"),
                centre_lng=Decimal("72.344200"),
                radius_km=Decimal("3"),
                fee=8000,
                active=True,
            )
        )
        ali = await add_customer(session, store_id, ids[0], "4", "+998901110001")
        zara = await add_customer(session, store_id, ids[0], "3", "+998901110002")
    yield unit_of_work, store_id, ids[0], ali, zara
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in TABLES:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


def request(address_id, client_id=None):
    return PlaceRequest(
        client_id=client_id or str(uuid.uuid4()),
        address_id=address_id,
        substitution_policy=SubstitutionPolicy.CALL_ME,
        payment_method=OrderPayment.CASH,
    )


async def place(unit_of_work, customer, client_id=None):
    user_id, address_id = customer
    async with unit_of_work() as session:
        order, _ = await build(session).place(
            CartOwner(user_id=user_id), request(address_id, client_id)
        )
        return order.id


async def count(session, model, store_id):
    return await session.scalar(select(func.count()).where(model.store_id == store_id))


async def test_concurrent_same_client_id_creates_one_order(committed):
    unit_of_work, store_id, product, ali, _ = committed
    client_id = str(uuid.uuid4())
    ids = await asyncio.gather(*(place(unit_of_work, ali, client_id) for _ in range(3)))
    assert len(set(ids)) == 1
    async with unit_of_work() as session:
        assert await count(session, OrderRow, store_id) == 1
        assert (await level_of(session, store_id, product)).reserved == Decimal("4.000")


async def test_insufficient_stock_leaves_no_order_no_reservation_and_cart_intact(committed):
    unit_of_work, store_id, product, ali, _ = committed
    async with unit_of_work() as session:
        await adjust(session).adjust(store_id, None, product, "-2", "damage")
    with pytest.raises(OrderInsufficientStock):
        await place(unit_of_work, ali)
    async with unit_of_work() as session:
        assert await count(session, OrderRow, store_id) == 0
        assert await count(session, StockReservationRow, store_id) == 0
        assert (await level_of(session, store_id, product)).reserved == Decimal("0.000")
        assert await count(session, CartItemRow, store_id) == 2


async def test_two_customers_racing_for_the_last_units_only_one_wins(committed):
    unit_of_work, store_id, product, ali, zara = committed
    results = await asyncio.gather(
        place(unit_of_work, ali), place(unit_of_work, zara), return_exceptions=True
    )
    wins = [r for r in results if isinstance(r, str)]
    losses = [r for r in results if isinstance(r, OrderInsufficientStock)]
    assert (len(wins), len(losses)) == (1, 1)
    async with unit_of_work() as session:
        assert await count(session, OrderRow, store_id) == 1
        level = await level_of(session, store_id, product)
        assert level.on_hand - level.reserved >= 0


async def edit_cart(unit_of_work, store_id, cart_id, product_id, qty, started, done):
    await asyncio.wait_for(started.wait(), 5)
    async with unit_of_work() as session:
        await SqlCartRepo(session).upsert(store_id, cart_id, product_id, Decimal(qty), clock.now())
        done.set()


async def test_cart_edit_racing_with_placement_is_either_ordered_or_kept_never_lost(committed):
    unit_of_work, store_id, product, ali, _ = committed
    user_id, address_id = ali
    async with unit_of_work() as session:
        cart_id = await session.scalar(select(CartRow.id).where(CartRow.user_id == user_id))
    started = asyncio.Event()
    edited = asyncio.Event()

    async def placing():
        async with unit_of_work() as session:
            service = build(session)
            await service.cart.carts.lock(store_id, cart_id)
            started.set()
            await asyncio.sleep(0.2)
            assert not edited.is_set()
            order, _ = await service.place(CartOwner(user_id=user_id), request(address_id))
            return order

    order, _ = await asyncio.gather(
        placing(), edit_cart(unit_of_work, store_id, cart_id, product, "2", started, edited)
    )
    async with unit_of_work() as session:
        left = await session.scalar(select(CartItemRow.qty).where(CartItemRow.cart_id == cart_id))
    assert order.items[0].requested_qty == Decimal("4.000")
    assert left == Decimal("2.000")


async def test_cart_edit_committed_before_placement_is_what_gets_ordered(committed):
    unit_of_work, store_id, product, ali, _ = committed
    user_id, _ = ali
    async with unit_of_work() as session:
        cart_id = await session.scalar(select(CartRow.id).where(CartRow.user_id == user_id))
        await SqlCartRepo(session).upsert(store_id, cart_id, product, Decimal("1"), clock.now())
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        assert await count(session, CartItemRow, store_id) == 1
        qty = await session.scalar(
            select(OrderItemRow.requested_qty).where(OrderItemRow.order_id == order_id)
        )
    assert qty == Decimal("1.000")
