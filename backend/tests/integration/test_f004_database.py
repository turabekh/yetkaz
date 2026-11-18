import uuid
from contextlib import asynccontextmanager

import pytest
from alembic import command
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.deps import DbSession
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import StoreRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration import conftest
from tests.integration.conftest import alembic_config, reset_schema

ISOLATION_SLUG = "isolation-check"


def unique_slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def store_count(session: AsyncSession, slug: str) -> int:
    return await session.scalar(
        select(func.count()).select_from(StoreRow).where(StoreRow.slug == slug)
    )


async def test_extensions_pg_trgm_and_vector_are_enabled(db_session: AsyncSession):
    names = set((await db_session.scalars(text("SELECT extname FROM pg_extension"))).all())
    assert {"pg_trgm", "vector"} <= names


async def test_trigram_similarity_and_vector_types_work(db_session: AsyncSession):
    similarity = await db_session.scalar(text("SELECT similarity('olma', 'olmaa')"))
    distance = await db_session.scalar(text("SELECT '[1,0]'::vector <-> '[0,0]'::vector"))
    assert similarity > 0.3
    assert distance == pytest.approx(1.0)


async def test_stores_table_fills_uuid7_id_and_timestamps(db_session: AsyncSession):
    store = StoreRow(name="Ali do'koni", slug="ali")
    db_session.add(store)
    await db_session.flush()
    await db_session.refresh(store)
    assert uuid.UUID(store.id).version == 7
    assert store.created_at.tzinfo is not None
    assert store.updated_at.tzinfo is not None


async def test_store_slug_is_unique(db_session: AsyncSession):
    db_session.add(StoreRow(name="Zara", slug="zara"))
    await db_session.flush()
    db_session.add(StoreRow(name="Zara 2", slug="zara"))
    with pytest.raises(IntegrityError):
        await db_session.flush()


@pytest.mark.parametrize("run", ["first", "second"])
async def test_each_test_starts_clean_even_after_commit(db_session: AsyncSession, run: str):
    assert await store_count(db_session, ISOLATION_SLUG) == 0
    db_session.add(StoreRow(name=f"Sam {run}", slug=ISOLATION_SLUG))
    await db_session.commit()
    assert await store_count(db_session, ISOLATION_SLUG) == 1


async def add_store_then_fail(unit_of_work, slug: str) -> None:
    async with unit_of_work() as session:
        session.add(StoreRow(name="Sam", slug=slug))
        await session.flush()
        raise RuntimeError


async def delete_stores(engine: AsyncEngine, *slugs: str) -> None:
    async with engine.begin() as connection:
        await connection.execute(StoreRow.__table__.delete().where(StoreRow.slug.in_(slugs)))


async def test_unit_of_work_commits_on_success_and_rolls_back_on_error(db_engine: AsyncEngine):
    rolled_back, committed = unique_slug("uow-rolled-back"), unique_slug("uow-committed")
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    try:
        with pytest.raises(RuntimeError):
            await add_store_then_fail(unit_of_work, rolled_back)
        async with unit_of_work() as session:
            session.add(StoreRow(name="Ali", slug=committed))
        async with unit_of_work() as session:
            assert await store_count(session, rolled_back) == 0
            assert await store_count(session, committed) == 1
    finally:
        await delete_stores(db_engine, rolled_back, committed)


def client_for(application, raise_app_exceptions: bool = True) -> AsyncClient:
    transport = ASGITransport(app=application, raise_app_exceptions=raise_app_exceptions)
    return AsyncClient(transport=transport, base_url="http://t")


async def test_api_session_dependency_yields_the_unit_of_work_session(
    migrated_database: str, db_session: AsyncSession
):
    application = create_app(migrated_database)

    @asynccontextmanager
    async def test_unit_of_work():
        yield db_session

    application.state.unit_of_work = test_unit_of_work

    @application.post("/api/_probe")
    async def probe(session: DbSession):
        session.add(StoreRow(name="Zara", slug="probe"))
        await session.flush()
        return {"same": session is db_session}

    try:
        async with client_for(application) as client:
            response = await client.post("/api/_probe")
    finally:
        await application.state.engine.dispose()
    assert response.json() == {"same": True}
    assert await store_count(db_session, "probe") == 1


async def test_failing_commit_returns_500_not_200(migrated_database: str):
    application = create_app(migrated_database)

    @asynccontextmanager
    async def unit_of_work_whose_commit_raises():
        yield object()
        raise RuntimeError("commit failed")

    application.state.unit_of_work = unit_of_work_whose_commit_raises

    @application.post("/api/_probe")
    async def probe(session: DbSession):
        return {"ok": True}

    try:
        async with client_for(application, raise_app_exceptions=False) as client:
            response = await client.post("/api/_probe")
    finally:
        await application.state.engine.dispose()
    assert response.status_code == 500


async def test_real_unit_of_work_commits_a_store_written_through_the_api(
    migrated_database: str, db_engine: AsyncEngine
):
    slug = unique_slug("api-committed")
    application = create_app(migrated_database)

    @application.post("/api/_probe")
    async def probe(session: DbSession):
        session.add(StoreRow(name="Ali", slug=slug))
        return {"ok": True}

    try:
        async with client_for(application) as client:
            response = await client.post("/api/_probe")
        assert response.status_code == 200
        async with AsyncSession(db_engine) as fresh:
            assert await store_count(fresh, slug) == 1
    finally:
        await application.state.engine.dispose()
        await delete_stores(db_engine, slug)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://u:p@db:5432/yetkaz",
        "postgresql+asyncpg://u:p@db:5432/shop",
    ],
)
async def test_reset_schema_refuses_a_database_not_named_test(url: str):
    with pytest.raises(RuntimeError):
        await reset_schema(url)


def test_reset_schema_refuses_the_dev_database_even_if_named_test(monkeypatch):
    dev_url = "postgresql+asyncpg://u:p@db:5432/shop_test"
    monkeypatch.setattr(conftest, "get_settings", lambda: AppSettings(database_url=dev_url))
    with pytest.raises(RuntimeError):
        conftest.refuse_unless_test_database(dev_url)


def test_models_match_migrations(migrated_database: str):
    command.check(alembic_config(migrated_database))


def test_migrations_downgrade_to_base_and_upgrade_again(migrated_database: str):
    config = alembic_config(migrated_database)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)
