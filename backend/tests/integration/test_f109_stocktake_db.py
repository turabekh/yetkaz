import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.inventory.entities import MovementType
from app.core.inventory.errors import (
    StocktakeAlreadyOpen,
    StocktakeNegativeResult,
    StocktakeNotCounting,
    StocktakeProductOutOfScope,
)
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow, CategoryRow, ProductRow, StockMovementRow
from app.infra.inventory import stocktake_service_factory
from tests.integration.test_f106_stock_ledger_db import level_of, move, seed

build = stocktake_service_factory(FixedClock())


async def stock(service, store_id, product_id, qty, kind=MovementType.RECEIPT):
    await service.inventory.post(store_id, [move(product_id, qty, kind)])


async def test_start_freezes_expected_and_later_movements_do_not_change_it(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build(db_session)
    await stock(service, store_id, a, "10")
    started = await service.start(store_id, None, "all")
    assert {r.line.product_id: r.line.expected for r in started.lines} == {
        a: Decimal("10.000"),
        b: Decimal("0.000"),
    }
    await stock(service, store_id, a, "-3", MovementType.SALE_ONLINE)
    review = await service.review(store_id, started.stocktake.id)
    row = next(r for r in review.lines if r.line.product_id == a)
    assert (row.line.expected, row.since_start, row.on_hand) == (
        Decimal("10.000"),
        Decimal("-3.000"),
        Decimal("7.000"),
    )


async def test_posting_accounts_for_movements_during_count_and_skips_uncounted(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build(db_session)
    await stock(service, store_id, a, "10")
    await stock(service, store_id, b, "4")
    await db_session.execute(
        ProductRow.__table__.update().where(ProductRow.id == a).values(last_cost=2000)
    )
    started = await service.start(store_id, None, "all")
    sid = started.stocktake.id
    await service.set_count(store_id, None, sid, a, "8")
    await stock(service, store_id, a, "-3", MovementType.SALE_ONLINE)
    await stock(service, store_id, a, "5")
    review = await service.review(store_id, sid)
    row = next(r for r in review.lines if r.line.product_id == a)
    assert (row.line.on_hand_at_count, row.difference, row.value_impact) == (
        Decimal("10.000"),
        Decimal("-2.000"),
        -4000,
    )
    posted = await service.post(store_id, None, sid)
    assert posted.stocktake.status.value == "posted"
    assert (await level_of(db_session, store_id, a)).on_hand == Decimal("10.000")
    applied = next(r for r in posted.lines if r.line.product_id == a)
    assert (applied.difference, applied.value_impact) == (Decimal("-2.000"), -4000)
    again = next(r for r in (await service.review(store_id, sid)).lines if r.line.product_id == a)
    assert (again.difference, again.value_impact) == (Decimal("-2.000"), -4000)
    assert (await level_of(db_session, store_id, b)).on_hand == Decimal("4.000")
    moves = list(
        await db_session.scalars(
            select(StockMovementRow).where(StockMovementRow.ref_type == "stocktake")
        )
    )
    assert [(m.product_id, m.type, m.qty, m.ref_id) for m in moves] == [
        (a, "adjust", Decimal("-2.000"), sid)
    ]
    actions = list(
        await db_session.scalars(
            select(AuditLogRow.action)
            .where(AuditLogRow.entity_id == sid)
            .order_by(AuditLogRow.created_at, AuditLogRow.action)
        )
    )
    assert sorted(actions) == ["stocktake.post", "stocktake.start"]
    with pytest.raises(StocktakeNotCounting):
        await service.post(store_id, None, sid)


async def test_category_count_covers_descendant_categories_only(db_session):
    store_id, (a, b, c) = await seed(db_session, 3)
    parent, child, other = new_id(), new_id(), new_id()
    db_session.add(CategoryRow(id=parent, store_id=store_id, name_uz="Ali", name_ru="A"))
    db_session.add(CategoryRow(id=other, store_id=store_id, name_uz="Zara", name_ru="Z"))
    await db_session.flush()
    db_session.add(
        CategoryRow(id=child, store_id=store_id, parent_id=parent, name_uz="Sam", name_ru="S")
    )
    await db_session.flush()
    for product_id, category in ((a, parent), (b, child), (c, other)):
        await db_session.execute(
            ProductRow.__table__.update()
            .where(ProductRow.id == product_id)
            .values(category_id=category)
        )
    service = build(db_session)
    started = await service.start(store_id, None, "category", parent)
    assert sorted(r.line.product_id for r in started.lines) == sorted([a, b])
    with pytest.raises(StocktakeProductOutOfScope):
        await service.add_count(store_id, None, started.stocktake.id, c, "1")
    with pytest.raises(StocktakeAlreadyOpen):
        await service.start(store_id, None, "all")
    await service.cancel(store_id, None, started.stocktake.id)
    again = await service.start(store_id, None, "all")
    assert again.stocktake.number == 2


async def test_scan_adds_steps_to_counted(db_session):
    store_id, (a, _) = await seed(db_session)
    service = build(db_session)
    sid = (await service.start(store_id, None, "all")).stocktake.id
    await service.add_count(store_id, None, sid, a, "1")
    row = await service.add_count(store_id, None, sid, a, "0.5")
    assert row.line.counted == Decimal("1.500")


async def test_sale_after_count_is_kept_so_post_ends_at_counted_minus_sale(db_session):
    store_id, (a, _) = await seed(db_session)
    service = build(db_session)
    await stock(service, store_id, a, "10")
    sid = (await service.start(store_id, None, "all")).stocktake.id
    await service.set_count(store_id, None, sid, a, "9")
    await stock(service, store_id, a, "-2", MovementType.SALE_ONLINE)
    await service.post(store_id, None, sid)
    assert (await level_of(db_session, store_id, a)).on_hand == Decimal("7.000")


async def test_absolute_count_recaptures_on_hand_but_scan_keeps_first_capture(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build(db_session)
    await stock(service, store_id, a, "10")
    await stock(service, store_id, b, "10")
    sid = (await service.start(store_id, None, "all")).stocktake.id
    await service.add_count(store_id, None, sid, a, "1")
    await service.set_count(store_id, None, sid, b, "4")
    await stock(service, store_id, a, "-3", MovementType.SALE_ONLINE)
    await stock(service, store_id, b, "-3", MovementType.SALE_ONLINE)
    scanned = await service.add_count(store_id, None, sid, a, "1")
    assert (scanned.line.on_hand_at_count, scanned.difference) == (
        Decimal("10.000"),
        Decimal("-8.000"),
    )
    recounted = await service.set_count(store_id, None, sid, b, "5")
    assert (recounted.line.on_hand_at_count, recounted.difference) == (
        Decimal("7.000"),
        Decimal("-2.000"),
    )


async def test_post_refuses_whole_stocktake_when_a_line_would_go_negative(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build(db_session)
    await stock(service, store_id, a, "5")
    await stock(service, store_id, b, "5")
    sid = (await service.start(store_id, None, "all")).stocktake.id
    await service.set_count(store_id, None, sid, a, "1")
    await service.set_count(store_id, None, sid, b, "6")
    await stock(service, store_id, a, "-4", MovementType.SALE_ONLINE)
    await settings_service_factory(FixedClock())(db_session).set(
        "inventory.allow_negative", False, store_id
    )
    service = build(db_session)
    with pytest.raises(StocktakeNegativeResult) as caught:
        await service.post(store_id, None, sid)
    assert caught.value.fields == {a: "negative"}
    assert (await level_of(db_session, store_id, b)).on_hand == Decimal("5.000")
    assert (await service.review(store_id, sid)).stocktake.status.value == "counting"


async def test_posting_with_no_differences_marks_posted_and_writes_no_movements(db_session):
    store_id, (a, _) = await seed(db_session)
    service = build(db_session)
    await stock(service, store_id, a, "3")
    sid = (await service.start(store_id, None, "all")).stocktake.id
    await service.set_count(store_id, None, sid, a, "3")
    posted = await service.post(store_id, None, sid)
    assert posted.stocktake.status.value == "posted"
    assert posted.summary.changed_lines == 0
    count = await db_session.scalar(
        select(func.count())
        .select_from(StockMovementRow)
        .where(StockMovementRow.ref_type == "stocktake", StockMovementRow.ref_id == sid)
    )
    assert count == 0


async def test_deleting_an_empty_counted_category_keeps_the_scope_name(db_session):
    store_id, (a, _) = await seed(db_session)
    category = new_id()
    db_session.add(CategoryRow(id=category, store_id=store_id, name_uz="Zara", name_ru="Z"))
    await db_session.flush()
    await db_session.execute(
        ProductRow.__table__.update().where(ProductRow.id == a).values(category_id=category)
    )
    service = build(db_session)
    sid = (await service.start(store_id, None, "category", category)).stocktake.id
    await service.set_count(store_id, None, sid, a, "0")
    await service.post(store_id, None, sid)
    await db_session.execute(
        ProductRow.__table__.update().where(ProductRow.id == a).values(category_id=None)
    )
    await db_session.execute(CategoryRow.__table__.delete().where(CategoryRow.id == category))
    review = await service.review(store_id, sid)
    assert (review.stocktake.category_id, review.stocktake.category_name) == (None, "Zara")
    page = await service.list_stocktakes(store_id)
    assert (page.items[0].counted_lines, page.items[0].total_lines) == (1, 1)


@pytest.fixture
async def committed(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    async with unit_of_work() as session:
        store_id, ids = await seed(session, 1)
    yield unit_of_work, store_id, ids
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in (
            "stock_movements",
            "stock_levels",
            "stocktake_lines",
            "stocktakes",
            "audit_log",
            "config_values",
            "products",
        ):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def test_concurrent_starts_open_only_one_stocktake(committed):
    unit_of_work, store_id, _ = committed

    async def start():
        async with unit_of_work() as session:
            return await build(session).start(store_id, None, "all")

    results = await asyncio.gather(*(start() for _ in range(4)), return_exceptions=True)
    assert sum(isinstance(r, StocktakeAlreadyOpen) for r in results) == 3
    assert sum(not isinstance(r, Exception) for r in results) == 1


async def test_movement_in_flight_during_start_lands_in_expected_or_since_never_both(committed):
    unit_of_work, store_id, (a,) = committed
    async with unit_of_work() as session:
        await stock(build(session), store_id, a, "10")
    holding = asyncio.Event()
    release = asyncio.Event()

    async def sale():
        async with unit_of_work() as session:
            await stock(build(session), store_id, a, "-2", MovementType.SALE_ONLINE)
            holding.set()
            await release.wait()

    async def start():
        await holding.wait()
        async with unit_of_work() as session:
            task = asyncio.create_task(build(session).start(store_id, None, "all"))
            await asyncio.sleep(0.2)
            assert not task.done()
            release.set()
            return await task

    _, started = await asyncio.gather(sale(), start())
    assert started.lines[0].line.expected == Decimal("8.000")
    async with unit_of_work() as session:
        await stock(build(session), store_id, a, "-1", MovementType.SALE_ONLINE)
    async with unit_of_work() as session:
        service = build(session)
        await service.set_count(store_id, None, started.stocktake.id, a, "6")
        review = await service.review(store_id, started.stocktake.id)
        assert (review.lines[0].since_start, review.lines[0].difference) == (
            Decimal("-1.000"),
            Decimal("-1.000"),
        )
        await service.post(store_id, None, started.stocktake.id)
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("6.000")
        count = await session.scalar(
            select(func.count()).where(StockMovementRow.ref_type == "stocktake")
        )
        assert count == 1
