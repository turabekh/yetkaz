import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.flags.registry import REGISTRY
from app.settings import get_settings

BACKEND = Path(__file__).resolve().parents[2]


def test_database_url() -> str:
    return get_settings().test_database_url


def plain_dsn(url: str, database: str | None = None) -> str:
    parsed = make_url(url).set(drivername="postgresql")
    if database is not None:
        parsed = parsed.set(database=database)
    return parsed.render_as_string(hide_password=False)


def alembic_config(url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logging"] = False
    return config


async def ensure_database(url: str) -> None:
    name = make_url(url).database
    connection = await asyncpg.connect(plain_dsn(url, "postgres"))
    try:
        exists = await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name)
        if not exists:
            await connection.execute(f'CREATE DATABASE "{name}"')
    finally:
        await connection.close()


def refuse_unless_test_database(url: str) -> None:
    name = make_url(url).database or ""
    dev_name = make_url(get_settings().database_url).database
    if not name.endswith("_test") or name == dev_name:
        raise RuntimeError(f"refusing to reset schema of non-test database {name!r}")


async def reset_schema(url: str) -> None:
    refuse_unless_test_database(url)
    connection = await asyncpg.connect(plain_dsn(url))
    try:
        await connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
        await connection.execute("CREATE SCHEMA public")
    finally:
        await connection.close()


@pytest.fixture(scope="session")
def migrated_database() -> str:
    url = test_database_url()
    refuse_unless_test_database(url)
    asyncio.run(ensure_database(url))
    asyncio.run(reset_schema(url))
    command.upgrade(alembic_config(url), "head")
    return url


@pytest.fixture
async def db_engine(migrated_database: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(migrated_database, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest.fixture
def voice_orders_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(REGISTRY, "voice.orders", replace(REGISTRY["voice.orders"], default=True))


HOST_B = "b.shop.test"


@pytest.fixture
async def store_b(db_session: AsyncSession, store_id: str) -> str:
    from app.core.accounts.entities import Role, Store
    from app.core.ids import new_id
    from app.infra.db.repos.accounts import SqlStoreRepo
    from tests.integration.test_f007_auth_api import add_user

    repo = SqlStoreRepo(db_session)
    store = Store(new_id(), "Shop B", "shop-b")
    await repo.add(store)
    await repo.add_domain(store.id, HOST_B)
    await add_user(db_session, store.id, "sam", [Role.OWNER])
    return store.id


@pytest.fixture
async def client_b(application: Any, store_b: str) -> AsyncIterator[Any]:
    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=application, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url=f"http://{HOST_B}") as http:
        yield http


@pytest.fixture
async def env_shop(committed: Any, monkeypatch: pytest.MonkeyPatch) -> str:
    from sqlalchemy import text

    unit_of_work, store_id = committed[0], committed[1]
    async with unit_of_work() as session:
        slug = await session.scalar(text("SELECT slug FROM stores WHERE id = :s"), {"s": store_id})
    monkeypatch.setattr("app.infra.accounts.fallback_slug", lambda: slug)
    return str(store_id)
