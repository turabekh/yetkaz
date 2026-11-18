import asyncio
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.clock import FixedClock
from app.core.inventory.errors import InventoryNegativeNotAllowed
from app.core.sales.entities import SaleLineDraft
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow, SaleLineRow, SaleRow, StockMovementRow
from app.infra.inventory import stock_adjustment_service_factory
from app.infra.sales import sale_service_factory
from tests.integration.test_f106_stock_ledger_db import level_of, movement_sum, seed

build = sale_service_factory(FixedClock())
adjust = stock_adjustment_service_factory(FixedClock())


@pytest.fixture
async def committed(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    async with unit_of_work() as session:
        store_id, ids = await seed(session, 1)
        await adjust(session).adjust(store_id, None, ids[0], "5", "opening")
    yield unit_of_work, store_id, ids[0]
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in (
            "sale_lines",
            "sales",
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


async def test_refused_sale_with_negative_off_leaves_no_sale_movement_or_audit(committed):
    unit_of_work, store_id, product = committed
    async with unit_of_work() as session:
        await settings_service_factory(FixedClock())(session).set(
            "inventory.allow_negative", False, store_id
        )
    with pytest.raises(InventoryNegativeNotAllowed):
        async with unit_of_work() as session:
            await build(session).complete(
                store_id, None, str(uuid.uuid4()), "cash", [SaleLineDraft(product, "6")]
            )
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).on_hand == Decimal("5.000")
        assert await count(session, SaleRow, store_id) == 0
        assert await count(session, SaleLineRow, store_id) == 0
        assert await count(session, StockMovementRow, store_id) == 1
        completes = await session.scalar(
            select(func.count()).where(
                AuditLogRow.store_id == store_id, AuditLogRow.action == "sale.complete"
            )
        )
        assert completes == 0


async def test_concurrent_submits_of_one_client_id_create_one_sale_and_one_movement(committed):
    unit_of_work, store_id, product = committed
    client_id = str(uuid.uuid4())

    async def submit():
        async with unit_of_work() as session:
            view, created = await build(session).complete(
                store_id, None, client_id, "cash", [SaleLineDraft(product, "1")]
            )
            return view.sale.id, created

    results = await asyncio.gather(submit(), submit())
    assert len({sale_id for sale_id, _ in results}) == 1
    assert sorted(created for _, created in results) == [False, True]
    async with unit_of_work() as session:
        assert await count(session, SaleRow, store_id) == 1
        assert (await level_of(session, store_id, product)).on_hand == Decimal("4.000")
        assert await movement_sum(session, store_id, product) == Decimal("4.000")


async def test_committed_sale_then_void_timeline_restores_on_hand_and_numbers_increase(committed):
    unit_of_work, store_id, product = committed
    async with unit_of_work() as session:
        first, _ = await build(session).complete(
            store_id, None, str(uuid.uuid4()), "cash", [SaleLineDraft(product, "2")]
        )
    async with unit_of_work() as session:
        second, _ = await build(session).complete(
            store_id, None, str(uuid.uuid4()), "card", [SaleLineDraft(product, "1")]
        )
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).on_hand == Decimal("2.000")
        await build(session).void(store_id, None, first.sale.id, "wrong item")
    async with unit_of_work() as session:
        assert (first.sale.number, second.sale.number) == (1, 2)
        assert (await level_of(session, store_id, product)).on_hand == Decimal("4.000")
        assert await movement_sum(session, store_id, product) == Decimal("4.000")
        row = await session.get(SaleRow, first.sale.id)
        assert (row.status, row.void_reason) == ("voided", "wrong item")
