import asyncio
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.inventory.entities import MovementDraft, MovementType, ReservationLine
from app.core.inventory.errors import InventoryNegativeNotAllowed
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import (
    ProductRow,
    StockLevelRow,
    StockMovementRow,
    StockReservationRow,
    StoreRow,
)
from app.infra.inventory import inventory_service_factory

T = MovementType
build_service = inventory_service_factory(FixedClock())


async def seed(session: AsyncSession, products: int = 2) -> tuple[str, list[str]]:
    store_id = new_id()
    session.add(StoreRow(id=store_id, name="Ali do'kon", slug=f"s-{store_id}"))
    await session.flush()
    ids = sorted(new_id() for _ in range(products))
    for index, product_id in enumerate(ids):
        session.add(
            ProductRow(
                id=product_id,
                store_id=store_id,
                name_uz=f"Mahsulot {index}",
                name_ru=f"Tovar {index}",
                unit="kg",
                step=Decimal("0.001"),
                price=1000,
            )
        )
    await session.flush()
    return store_id, ids


def move(product_id: str, qty: str, kind: MovementType = T.RECEIPT, **extra) -> MovementDraft:
    return MovementDraft(product_id, Decimal(qty), kind, "test", **extra)


async def level_of(session: AsyncSession, store_id: str, product_id: str) -> StockLevelRow:
    return (
        await session.execute(
            select(StockLevelRow)
            .where(StockLevelRow.store_id == store_id, StockLevelRow.product_id == product_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def movement_sum(session: AsyncSession, store_id: str, product_id: str) -> Decimal:
    total = await session.scalar(
        select(func.coalesce(func.sum(StockMovementRow.qty), 0)).where(
            StockMovementRow.store_id == store_id, StockMovementRow.product_id == product_id
        )
    )
    return Decimal(total)


async def test_post_writes_movements_levels_and_last_cost_in_postgres(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build_service(db_session)
    await service.post(store_id, [move(a, "3.5", unit_cost=12000), move(b, "-1", T.WRITEOFF)])
    assert (await level_of(db_session, store_id, a)).on_hand == Decimal("3.500")
    assert (await level_of(db_session, store_id, b)).on_hand == Decimal("-1.000")
    cost = await db_session.scalar(select(ProductRow.last_cost).where(ProductRow.id == a))
    assert cost == 12000


async def test_negative_setting_off_refuses_post_in_postgres(db_session):
    store_id, (a, _) = await seed(db_session)
    settings_service = settings_service_factory(FixedClock())(db_session)
    await settings_service.set("inventory.allow_negative", False, store_id)
    with pytest.raises(InventoryNegativeNotAllowed):
        await build_service(db_session).post(store_id, [move(a, "-1", T.SALE_ONLINE)])


async def test_stock_movements_are_append_only(db_session):
    store_id, (a, _) = await seed(db_session)
    await build_service(db_session).post(store_id, [move(a, "1")])
    for statement in ("UPDATE stock_movements SET note = 'x'", "DELETE FROM stock_movements"):
        with pytest.raises(DBAPIError, match="append-only"):
            async with db_session.begin_nested():
                await db_session.execute(text(statement))


async def test_db_rejects_movement_with_wrong_sign(db_session):
    store_id, (a, _) = await seed(db_session)
    with pytest.raises(DBAPIError, match="ck_stock_movements_qty_sign"):
        async with db_session.begin_nested():
            await db_session.execute(
                text(
                    "INSERT INTO stock_movements (id, store_id, product_id, qty, type, ref_type)"
                    " VALUES (:id, :s, :p, 1, 'writeoff', 't')"
                ),
                {"id": new_id(), "s": store_id, "p": a},
            )


async def test_reserve_and_release_are_exact_and_idempotent_in_postgres(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build_service(db_session)
    await service.post(store_id, [move(a, "10"), move(b, "10")])
    order = new_id()
    lines = [ReservationLine(a, Decimal("2.250")), ReservationLine(b, Decimal("1"))]
    await service.reserve(store_id, "order", order, lines)
    await service.reserve(store_id, "order", order, lines)
    assert (await level_of(db_session, store_id, a)).reserved == Decimal("2.250")
    await service.release(store_id, "order", order, a)
    await service.release(store_id, "order", order, a)
    assert (await level_of(db_session, store_id, a)).reserved == Decimal("0.000")
    assert (await level_of(db_session, store_id, b)).reserved == Decimal("1.000")
    await service.release(store_id, "order", order)
    assert (await level_of(db_session, store_id, b)).reserved == Decimal("0.000")


KINDS = st.sampled_from(list(MovementType))
QTYS = st.decimals(min_value=Decimal("0.001"), max_value=Decimal("500"), places=3)
STEP = st.tuples(st.integers(0, 2), KINDS, QTYS, st.booleans())
BATCHES = st.lists(st.lists(STEP, min_size=1, max_size=4), min_size=1, max_size=6)


def signed(kind: MovementType, qty: Decimal, flip: bool) -> Decimal:
    if kind in (T.RECEIPT, T.RETURN):
        return qty
    if kind is T.ADJUST:
        return -qty if flip else qty
    return -qty


async def run_sequence(url: str, batches) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            session = AsyncSession(bind=connection, expire_on_commit=False)
            try:
                store_id, ids = await seed(session, 3)
                service = build_service(session)
                for batch in batches:
                    drafts = [
                        MovementDraft(ids[i], signed(kind, qty, flip), kind, "prop")
                        for i, kind, qty, flip in batch
                    ]
                    await service.post(store_id, drafts)
                for product_id in ids:
                    total = await movement_sum(session, store_id, product_id)
                    levels = await service.levels_for(store_id, [product_id])
                    assert levels[product_id].on_hand == total
            finally:
                await session.close()
                await transaction.rollback()
    finally:
        await engine.dispose()


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(batches=BATCHES)
def test_on_hand_equals_sum_of_movements_for_any_sequence_of_posts(migrated_database, batches):
    asyncio.run(run_sequence(migrated_database, batches))


@pytest.fixture
async def committed(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    async with unit_of_work() as session:
        store_id, ids = await seed(session, 2)
    yield unit_of_work, store_id, ids
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in (
            "stock_movements",
            "stock_reservations",
            "stock_levels",
            "audit_log",
            "config_values",
            "products",
        ):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def post_committed(unit_of_work, store_id: str, drafts) -> None:
    async with unit_of_work() as session:
        await build_service(session).post(store_id, drafts)


async def test_concurrent_posts_on_one_product_do_not_lose_updates(committed):
    unit_of_work, store_id, (a, _) = committed
    await asyncio.gather(
        *(post_committed(unit_of_work, store_id, [move(a, "1.5")]) for _ in range(12))
    )
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("18.000")
        assert await movement_sum(session, store_id, a) == Decimal("18.000")


async def wait_until_blocked_by(unit_of_work, holder_pid: int) -> None:
    for _ in range(200):
        async with unit_of_work() as session:
            waiting = await session.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity"
                    " WHERE datname = current_database()"
                    " AND :holder = ANY(pg_blocking_pids(pid))"
                ),
                {"holder": holder_pid},
            )
        if waiting:
            return
        await asyncio.sleep(0.025)
    raise AssertionError("second post never blocked on the holder")


async def test_post_in_reverse_input_order_waits_on_lowest_product_before_locking_higher(
    committed,
):
    unit_of_work, store_id, (low, high) = committed
    await post_committed(unit_of_work, store_id, [move(low, "1"), move(high, "1")])
    blocked = None
    try:
        async with unit_of_work() as holder:
            holder_pid = await holder.scalar(text("SELECT pg_backend_pid()"))
            await holder.execute(
                select(StockLevelRow.product_id)
                .where(StockLevelRow.store_id == store_id, StockLevelRow.product_id == low)
                .with_for_update()
            )
            blocked = asyncio.create_task(
                post_committed(unit_of_work, store_id, [move(high, "1"), move(low, "1")])
            )
            await wait_until_blocked_by(unit_of_work, holder_pid)
            async with unit_of_work() as probe:
                locked = await probe.scalar(
                    select(StockLevelRow.product_id)
                    .where(StockLevelRow.store_id == store_id, StockLevelRow.product_id == high)
                    .with_for_update(nowait=True)
                )
            assert locked == high
        await asyncio.wait_for(blocked, timeout=10)
    finally:
        if blocked is not None and not blocked.done():
            blocked.cancel()
            await asyncio.gather(blocked, return_exceptions=True)
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, low)).on_hand == Decimal("2.000")
        assert (await level_of(session, store_id, high)).on_hand == Decimal("2.000")


async def release_committed(unit_of_work, store_id: str, ref_id: str) -> None:
    async with unit_of_work() as session:
        await build_service(session).release(store_id, "order", ref_id)


async def reserve_committed(unit_of_work, store_id: str, ref_id: str, lines) -> None:
    async with unit_of_work() as session:
        await build_service(session).reserve(store_id, "order", ref_id, lines)


async def open_reservation_count(session: AsyncSession, store_id: str) -> int:
    return await session.scalar(
        select(func.count())
        .select_from(StockReservationRow)
        .where(StockReservationRow.store_id == store_id, StockReservationRow.released_at.is_(None))
    )


async def test_concurrent_reserves_and_releases_of_one_ref_stay_exact(committed):
    unit_of_work, store_id, (a, _) = committed
    order = new_id()
    lines = [ReservationLine(a, Decimal("2.5"))]
    await asyncio.gather(
        *(reserve_committed(unit_of_work, store_id, order, lines) for _ in range(6))
    )
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).reserved == Decimal("2.500")
        assert await open_reservation_count(session, store_id) == 1
    await asyncio.gather(*(release_committed(unit_of_work, store_id, order) for _ in range(6)))
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).reserved == Decimal("0.000")
        assert await open_reservation_count(session, store_id) == 0


async def test_raising_stock_into_negative_succeeds_with_setting_off_in_postgres(db_session):
    store_id, (a, _) = await seed(db_session)
    service = build_service(db_session)
    await service.post(store_id, [move(a, "-5", T.SALE_ONLINE)])
    settings_service = settings_service_factory(FixedClock())(db_session)
    await settings_service.set("inventory.allow_negative", False, store_id)
    service = build_service(db_session)
    await service.post(store_id, [move(a, "2")])
    await service.post(store_id, [move(a, "1", T.RETURN)])
    await service.post(store_id, [move(a, "0.5", T.ADJUST)])
    assert (await level_of(db_session, store_id, a)).on_hand == Decimal("-1.500")
    with pytest.raises(InventoryNegativeNotAllowed):
        await service.post(store_id, [move(a, "-1", T.SALE_INSTORE)])
