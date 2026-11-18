import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.clock import FixedClock
from app.core.inventory.errors import InventoryNegativeNotAllowed
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow, StockDocumentRow, StockMovementRow
from app.infra.inventory import stock_adjustment_service_factory
from tests.integration.test_f106_stock_ledger_db import level_of, movement_sum, seed

build = stock_adjustment_service_factory(FixedClock())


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
            "stock_documents",
            "audit_log",
            "config_values",
            "products",
        ):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def count(session, model, store_id: str) -> int:
    return await session.scalar(select(func.count()).where(model.store_id == store_id))


async def test_committed_write_off_persists_document_movement_level_and_audit(committed):
    unit_of_work, store_id, (a,) = committed
    async with unit_of_work() as session:
        await build(session).adjust(store_id, None, a, "5", "opening")
    async with unit_of_work() as session:
        await build(session).write_off(store_id, None, a, "2", "expired")
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("3.000")
        assert await movement_sum(session, store_id, a) == Decimal("3.000")
        assert await count(session, StockDocumentRow, store_id) == 2
        actions = await session.scalars(
            select(AuditLogRow.action)
            .where(AuditLogRow.store_id == store_id, AuditLogRow.action.like("stock.%"))
            .order_by(AuditLogRow.created_at, AuditLogRow.id)
        )
        assert sorted(actions) == ["stock.adjust", "stock.writeoff"]


async def test_refused_write_off_with_negative_off_rolls_back_document_and_audit(committed):
    unit_of_work, store_id, (a,) = committed
    async with unit_of_work() as session:
        await settings_service_factory(FixedClock())(session).set(
            "inventory.allow_negative", False, store_id
        )
        await build(session).adjust(store_id, None, a, "1", "opening")
    with pytest.raises(InventoryNegativeNotAllowed):
        async with unit_of_work() as session:
            await build(session).write_off(store_id, None, a, "2", "lost")
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("1.000")
        assert await count(session, StockDocumentRow, store_id) == 1
        assert await count(session, StockMovementRow, store_id) == 1
        writeoffs = await session.scalar(
            select(func.count()).where(
                AuditLogRow.store_id == store_id, AuditLogRow.action == "stock.writeoff"
            )
        )
        assert writeoffs == 0


async def test_concurrent_write_offs_on_one_product_both_apply(committed):
    unit_of_work, store_id, (a,) = committed
    async with unit_of_work() as session:
        await build(session).adjust(store_id, None, a, "10", "opening")

    async def write_off():
        async with unit_of_work() as session:
            await build(session).write_off(store_id, None, a, "1.5", "damaged")

    await asyncio.gather(*(write_off() for _ in range(4)))
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, a)).on_hand == Decimal("4.000")
        assert await movement_sum(session, store_id, a) == Decimal("4.000")
