import asyncio
import uuid
from datetime import UTC, datetime

import asyncpg
import pytest
from alembic import command

from tests.integration.conftest import alembic_config, plain_dsn

T0 = datetime(2026, 1, 1, 10, tzinfo=UTC)
T1 = datetime(2026, 1, 1, 11, tzinfo=UTC)


async def seed_at_f109(dsn: str) -> list[str]:
    connection = await asyncpg.connect(dsn)
    try:
        store, product = str(uuid.uuid4()), str(uuid.uuid4())
        await connection.execute(
            "INSERT INTO stores (id, name, slug) VALUES ($1, 'Ali', $2)",
            store,
            f"seq-{store[:8]}",
        )
        await connection.execute(
            "INSERT INTO products (id, store_id, name_uz, name_ru, unit, step, price,"
            " is_weighed, track_expiry, active, search_text)"
            " VALUES ($1, $2, 'Anor', 'Anor-ru', 'kg', 0.001, 1000, false, false, true, 'anor')",
            product,
            store,
        )
        ids = [
            "00000000-0000-7000-8000-00000000000c",
            "00000000-0000-7000-8000-00000000000a",
            "00000000-0000-7000-8000-00000000000b",
        ]
        stamps = [T1, T0, T0]
        for movement_id, stamp in zip(ids, stamps, strict=True):
            await connection.execute(
                "INSERT INTO stock_movements (id, store_id, product_id, qty, type, ref_type,"
                " created_at) VALUES ($1, $2, $3, 1, 'adjust', 'adjustment', $4)",
                movement_id,
                store,
                product,
                stamp,
            )
        return [store, product, *ids]
    finally:
        await connection.close()


async def check_after_upgrade(dsn: str, store: str, product: str, ids: list[str]) -> None:
    connection = await asyncpg.connect(dsn)
    try:
        rows = await connection.fetch(
            "SELECT id::text AS id, seq FROM stock_movements WHERE store_id = $1 ORDER BY seq",
            store,
        )
        assert [r["id"] for r in rows] == [ids[1], ids[2], ids[0]]
        seqs = [r["seq"] for r in rows]
        assert seqs == list(range(seqs[0], seqs[0] + 3))
        top = await connection.fetchval("SELECT max(seq) FROM stock_movements")
        fresh = await connection.fetchval(
            "INSERT INTO stock_movements (id, store_id, product_id, qty, type, ref_type)"
            " VALUES ($1, $2, $3, 1, 'adjust', 'adjustment') RETURNING seq",
            str(uuid.uuid4()),
            store,
            product,
        )
        assert fresh == top + 1
        with pytest.raises(asyncpg.PostgresError):
            await connection.execute(
                "UPDATE stock_movements SET qty = 5 WHERE id = $1::uuid", ids[0]
            )
    finally:
        await connection.close()


def test_f110_backfills_seq_in_created_at_then_id_order_and_keeps_the_ledger_append_only(
    migrated_database: str,
):
    config = alembic_config(migrated_database)
    dsn = plain_dsn(migrated_database)
    command.downgrade(config, "f109")
    try:
        store, product, *ids = asyncio.run(seed_at_f109(dsn))
        command.upgrade(config, "f110")
        asyncio.run(check_after_upgrade(dsn, store, product, ids))
    finally:
        command.upgrade(config, "head")
