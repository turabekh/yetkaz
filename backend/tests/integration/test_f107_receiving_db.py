import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.clock import FixedClock
from app.core.inventory.entities import MovementType
from app.core.inventory.errors import (
    InventoryNegativeNotAllowed,
    ReceiptNotDraft,
    ReceiptNotReversible,
    SupplierNameTaken,
)
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import ProductRow, ReceiptRow, StockMovementRow
from app.infra.db.repos.receiving import SqlReceivingRepo
from app.infra.inventory import receiving_service_factory
from tests.integration.test_f106_stock_ledger_db import level_of, move, seed

build = receiving_service_factory(FixedClock())


async def test_post_writes_movements_levels_and_last_cost_then_reverse_restores(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build(db_session)
    draft = await service.create_receipt(store_id, None)
    await service.add_line(store_id, draft.receipt.id, a, "2.5", 12000)
    await service.add_line(store_id, draft.receipt.id, b, "1", 700)
    posted = await service.post(store_id, draft.receipt.id, None)
    assert posted.total == 30700
    assert (await level_of(db_session, store_id, a)).on_hand == Decimal("2.500")
    cost = await db_session.scalar(select(ProductRow.last_cost).where(ProductRow.id == a))
    assert cost == 12000
    counter = await service.reverse(store_id, draft.receipt.id, "wrong", None)
    assert (await level_of(db_session, store_id, a)).on_hand == Decimal("0.000")
    kinds = await db_session.scalars(
        select(StockMovementRow.ref_type).where(StockMovementRow.store_id == store_id)
    )
    assert sorted(kinds) == ["receipt", "receipt", "receipt_reversal", "receipt_reversal"]
    listed = await service.list_receipts(store_id)
    assert [(r.number, r.status.value, t.total) for r, t in listed.items] == [
        (2, "posted", 30700),
        (1, "reversed", 30700),
    ]
    assert counter.receipt.reverses_id == draft.receipt.id


async def test_supplier_name_unique_index_maps_to_name_taken(db_session):
    store_id, _ = await seed(db_session)
    service = build(db_session)
    first = await service.create_supplier(store_id, "Ali Savdo")
    with pytest.raises(SupplierNameTaken):
        await SqlReceivingRepo(db_session).add_supplier(
            type(first)(id=first.id[:-4] + "ffff", store_id=store_id, name="ALI SAVDO")
        )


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
            "receipt_lines",
            "receipts",
            "suppliers",
            "audit_log",
            "config_values",
            "products",
        ):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def test_concurrent_drafts_get_distinct_sequential_numbers(committed):
    unit_of_work, store_id, _ = committed

    async def create():
        async with unit_of_work() as session:
            return (await build(session).create_receipt(store_id, None)).receipt.number

    numbers = await asyncio.gather(*(create() for _ in range(8)))
    assert sorted(numbers) == list(range(1, 9))


async def test_two_concurrent_posts_of_one_receipt_post_it_once(committed):
    unit_of_work, store_id, (a,) = committed
    async with unit_of_work() as session:
        service = build(session)
        draft = await service.create_receipt(store_id, None)
        await service.add_line(store_id, draft.receipt.id, a, "3", 100)
    rid = draft.receipt.id

    async def post():
        async with unit_of_work() as session:
            await build(session).post(store_id, rid, None)

    results = await asyncio.gather(post(), post(), return_exceptions=True)
    assert sum(r is None for r in results) == 1
    assert sum(isinstance(r, ReceiptNotDraft) for r in results) == 1
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("3.000")
        status = await session.scalar(select(ReceiptRow.status).where(ReceiptRow.id == rid))
        assert status == "posted"


async def posted_receipt(unit_of_work, store_id: str, product_id: str, qty: str) -> str:
    async with unit_of_work() as session:
        service = build(session)
        draft = await service.create_receipt(store_id, None)
        await service.add_line(store_id, draft.receipt.id, product_id, qty, 100)
        await service.post(store_id, draft.receipt.id, None)
    return draft.receipt.id


async def test_reverse_and_post_of_one_product_run_concurrently_without_deadlock(committed):
    unit_of_work, store_id, (a,) = committed
    for _ in range(4):
        original = await posted_receipt(unit_of_work, store_id, a, "5")
        async with unit_of_work() as session:
            service = build(session)
            draft = await service.create_receipt(store_id, None)
            await service.add_line(store_id, draft.receipt.id, a, "2", 100)

        async def reverse(rid=original):
            async with unit_of_work() as session:
                await build(session).reverse(store_id, rid, "wrong", None)

        async def post(rid=draft.receipt.id):
            async with unit_of_work() as session:
                await build(session).post(store_id, rid, None)

        assert await asyncio.gather(reverse(), post(), return_exceptions=True) == [None, None]
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("8.000")


async def test_two_concurrent_reverses_reverse_once(committed):
    unit_of_work, store_id, (a,) = committed
    original = await posted_receipt(unit_of_work, store_id, a, "4")

    async def reverse():
        async with unit_of_work() as session:
            return await build(session).reverse(store_id, original, "wrong", None)

    results = await asyncio.gather(reverse(), reverse(), return_exceptions=True)
    assert sum(isinstance(r, ReceiptNotReversible) for r in results) == 1
    assert sum(not isinstance(r, Exception) for r in results) == 1
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("0.000")
        counters = await session.scalar(
            select(func.count()).where(ReceiptRow.reverses_id == original)
        )
        assert counters == 1


async def test_reverse_refused_by_negative_setting_leaves_original_posted(committed):
    unit_of_work, store_id, (a,) = committed
    original = await posted_receipt(unit_of_work, store_id, a, "4")
    async with unit_of_work() as session:
        await settings_service_factory(FixedClock())(session).set(
            "inventory.allow_negative", False, store_id
        )
        await build(session).inventory.post(store_id, [move(a, "-3", MovementType.SALE_ONLINE)])
    with pytest.raises(InventoryNegativeNotAllowed):
        async with unit_of_work() as session:
            await build(session).reverse(store_id, original, "wrong", None)
    async with unit_of_work() as session:
        row = await session.scalar(select(ReceiptRow).where(ReceiptRow.id == original))
        assert (row.status, row.reversed_by_id) == ("posted", None)
        assert (
            await session.scalar(select(func.count()).where(ReceiptRow.reverses_id == original))
            == 0
        )
        reversals = await session.scalar(
            select(func.count()).where(
                StockMovementRow.ref_type == "receipt_reversal",
                StockMovementRow.store_id == store_id,
            )
        )
        assert reversals == 0
        assert (await level_of(session, store_id, a)).on_hand == Decimal("1.000")
        nxt = await build(session).create_receipt(store_id, None)
        assert nxt.receipt.number > row.number


async def test_list_total_and_detail_total_agree_on_half_so_m_lines(db_session):
    store_id, (a, b) = await seed(db_session)
    service = build(db_session)
    draft = await service.create_receipt(store_id, None)
    await service.add_line(store_id, draft.receipt.id, a, "0.005", 100)
    await service.add_line(store_id, draft.receipt.id, b, "0.015", 100)
    detail = await service.view(store_id, draft.receipt.id)
    listed = await service.list_receipts(store_id)
    assert listed.items[0][1].total == detail.total == 3
    assert listed.items[0][1].line_count == 2
