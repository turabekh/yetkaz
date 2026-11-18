import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.accounts.entities import STAFF_ROLES, Role
from app.core.ids import new_id
from app.infra.auth.passwords import Argon2Hasher
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import (
    AuditLogRow,
    CategoryRow,
    ProductRow,
    RefreshTokenRow,
    StoreRow,
    UserRow,
)
from app.main import create_app
from app.seed import DEMO_STAFF_ROLES, demo_staff_username, log_demo_result, seed_demo
from app.settings import AppSettings

OWNER_PASSWORD = "owner-pass-1234"
DEMO_PASSWORD = "demo-staff-pass-99"


def settings(**extra) -> AppSettings:
    return AppSettings(
        app_env="test",
        seed_on_startup=False,
        owner_username="zara",
        owner_password=OWNER_PASSWORD,
        **extra,
    )


@pytest.fixture
def application(migrated_database: str):
    return create_app(migrated_database, secret_key="s" * 40, settings=settings())


@pytest.fixture
def unit_of_work(db_session: AsyncSession):
    @asynccontextmanager
    async def test_unit_of_work() -> AsyncIterator[AsyncSession]:
        yield db_session
        await db_session.flush()

    return test_unit_of_work


async def run_seed(application, unit_of_work, config: AppSettings | None = None):
    state = application.state
    try:
        return await seed_demo(
            unit_of_work, state.auth_service, state.staff_service, config or settings()
        )
    finally:
        await state.engine.dispose()


async def count(session: AsyncSession, row, *where) -> int:
    return await session.scalar(select(func.count()).select_from(row).where(*where))


async def users_by_name(session: AsyncSession) -> dict[str, UserRow]:
    rows = (await session.scalars(select(UserRow))).all()
    return {row.username: row for row in rows}


async def test_make_seed_creates_store_owner_staff_per_role_categories_and_products(
    application, unit_of_work, db_session
):
    result = await run_seed(application, unit_of_work)
    users = await users_by_name(db_session)
    assert await count(db_session, StoreRow, StoreRow.slug == "main") == 1
    assert users["zara"].roles == [Role.OWNER.value]
    for role in DEMO_STAFF_ROLES:
        assert users[demo_staff_username(role)].roles == [role.value]
    assert {role for row in users.values() for role in row.roles} == {r.value for r in STAFF_ROLES}
    assert result.categories_created == await count(db_session, CategoryRow) >= 7
    assert result.products_created == await count(db_session, ProductRow) >= 36
    names = (await db_session.execute(select(ProductRow.name_uz, ProductRow.name_ru))).all()
    assert all(uz and ru for uz, ru in names)


async def test_running_seed_twice_changes_no_counts_passwords_or_roles(
    application, unit_of_work, db_session
):
    await run_seed(application, unit_of_work)
    before = {
        name: (row.password_hash, list(row.roles))
        for name, row in (await users_by_name(db_session)).items()
    }
    counts = [await count(db_session, row) for row in (CategoryRow, ProductRow, AuditLogRow)]
    second = await run_seed(application, unit_of_work)
    db_session.expire_all()
    after = {
        name: (row.password_hash, list(row.roles))
        for name, row in (await users_by_name(db_session)).items()
    }
    assert (second.staff_created, second.categories_created, second.products_created) == (
        [],
        0,
        0,
    )
    assert after == before
    assert [await count(db_session, row) for row in (CategoryRow, ProductRow, AuditLogRow)] == (
        counts
    )


async def test_seed_keeps_a_changed_role_of_an_existing_demo_user(
    application, unit_of_work, db_session
):
    await run_seed(application, unit_of_work)
    picker = (await users_by_name(db_session))["demo.picker"]
    picker.roles = [Role.PICKER.value, Role.COURIER.value]
    await db_session.flush()
    await run_seed(application, unit_of_work)
    db_session.expire_all()
    assert (await users_by_name(db_session))["demo.picker"].roles == ["picker", "courier"]


async def test_demo_staff_use_the_env_password_when_it_is_long_enough(
    application, unit_of_work, db_session
):
    await run_seed(application, unit_of_work, settings(demo_staff_password=DEMO_PASSWORD))
    hasher = Argon2Hasher()
    users = await users_by_name(db_session)
    assert await hasher.verify(users["demo.cashier"].password_hash, DEMO_PASSWORD)


@pytest.mark.parametrize("configured", ["", "short-pass"])
async def test_demo_staff_get_random_passwords_never_logged_without_a_valid_env_password(
    application, unit_of_work, db_session, caplog, configured
):
    caplog.set_level("INFO", logger="app.seed")
    config = settings(demo_staff_password=configured)
    log_demo_result(await run_seed(application, unit_of_work, config), config)
    hasher = Argon2Hasher()
    users = await users_by_name(db_session)
    hashes = {users[demo_staff_username(role)].password_hash for role in DEMO_STAFF_ROLES}
    assert len(hashes) == len(DEMO_STAFF_ROLES)
    for candidate in (configured, OWNER_PASSWORD, "demo.admin"):
        assert not await hasher.verify(users["demo.admin"].password_hash, candidate)
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "random passwords" in messages
    assert not re.search(r"[A-Za-z0-9_-]{32}", messages)


async def test_seed_products_cover_every_unit_and_store_money_and_quantities_exactly(
    application, unit_of_work, db_session
):
    await run_seed(application, unit_of_work)
    rows = (await db_session.scalars(select(ProductRow))).all()
    assert {row.unit for row in rows} == {"piece", "kg", "l", "pack"}
    assert all(type(row.price) is int and row.price > 0 for row in rows)
    assert all(isinstance(row.step, Decimal) and row.step.as_tuple().exponent == -3 for row in rows)
    assert all(row.is_weighed == (row.unit == "kg") for row in rows)
    assert all(row.search_text == row.search_text.lower() for row in rows)


async def test_seeded_products_are_found_by_trigram_search_on_shared_words(
    application, unit_of_work, db_session
):
    await run_seed(application, unit_of_work)
    matches = (
        await db_session.scalars(
            select(ProductRow.name_uz).where(ProductRow.search_text.op("%>")("olma"))
        )
    ).all()
    assert {"Qizil olma", "Yashil olma"} <= set(matches)


async def test_root_category_name_is_unique_per_store(db_session):
    store = StoreRow(id=new_id(), name="Ali", slug=f"uq-{uuid.uuid4().hex[:8]}")
    db_session.add(store)
    await db_session.flush()
    db_session.add_all(
        [
            CategoryRow(store_id=store.id, name_uz="Non", name_ru="Хлеб", sort=0),
            CategoryRow(store_id=store.id, name_uz="Non", name_ru="Хлеб", sort=1),
        ]
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_product_name_is_unique_per_store(db_session):
    store = StoreRow(id=new_id(), name="Ali", slug=f"uqp-{uuid.uuid4().hex[:8]}")
    db_session.add(store)
    await db_session.flush()
    product = {
        "name_uz": "Sut",
        "name_ru": "Молоко",
        "unit": "l",
        "step": Decimal("0.5"),
        "price": 14000,
    }
    db_session.add_all(
        [ProductRow(store_id=store.id, **product), ProductRow(store_id=store.id, **product)]
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_seed_through_the_real_unit_of_work_commits(application, db_engine: AsyncEngine):
    slug = f"seed-{uuid.uuid4().hex[:8]}"
    state = application.state
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))

    def auth_service(session):
        return replace(state.auth_service(session), store_slug=slug)

    try:
        await seed_demo(unit_of_work, auth_service, state.staff_service, settings())
        async with unit_of_work() as session:
            store_id = await session.scalar(select(StoreRow.id).where(StoreRow.slug == slug))
            assert await count(session, ProductRow, ProductRow.store_id == store_id) >= 36
            assert await count(session, UserRow, UserRow.store_id == store_id) == 6
    finally:
        await state.engine.dispose()
        async with db_engine.begin() as connection:
            store_id = await connection.scalar(select(StoreRow.id).where(StoreRow.slug == slug))
            for row in (ProductRow, CategoryRow, AuditLogRow, RefreshTokenRow):
                await connection.execute(delete(row).where(row.store_id == store_id))
            await connection.execute(delete(UserRow).where(UserRow.store_id == store_id))
            await connection.execute(delete(StoreRow).where(StoreRow.id == store_id))
