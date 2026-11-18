import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.accounts.entities import ADMIN_ROLES, STAFF_ROLES, Role, User
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.infra.auth.passwords import Argon2Hasher
from app.infra.db.models import AuditLogRow, RefreshTokenRow, StoreRow, UserRow
from app.infra.db.repos.accounts import SqlRefreshTokenRepo, SqlStoreRepo, SqlUserRepo
from app.main import create_app
from app.seed import seed_owner_safely
from app.settings import AppSettings

PASSWORD = "zara-strong-pass-1"
SECRET = "integration-secret-key-for-f007-auth-tests"


def mount_probe_routes(application: FastAPI) -> None:
    @application.get("/api/_probe/admin", dependencies=[require_roles(ADMIN_ROLES)])
    async def admin_only():
        return {"ok": True}

    @application.get("/api/_probe/picker", dependencies=[require_roles(Role.PICKER)])
    async def picker_only():
        return {"ok": True}

    @application.get("/api/_probe/staff", dependencies=[require_roles(STAFF_ROLES)])
    async def any_staff():
        return {"ok": True}


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def application(migrated_database: str, db_session: AsyncSession, clock: FixedClock) -> FastAPI:
    settings = AppSettings(app_env="test", seed_on_startup=False)
    app = create_app(migrated_database, secret_key=SECRET, clock=clock, settings=settings)

    @asynccontextmanager
    async def test_unit_of_work() -> AsyncIterator[AsyncSession]:
        yield db_session
        await db_session.flush()

    app.state.unit_of_work = test_unit_of_work
    mount_probe_routes(app)
    return app


@pytest.fixture
async def client(application: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            yield http
    finally:
        await application.state.engine.dispose()


@pytest.fixture
async def store_id(application: FastAPI, db_session: AsyncSession) -> str:
    service = application.state.auth_service(db_session)
    owner = await service.ensure_store_and_owner("zara", PASSWORD)
    return owner.store_id


async def add_user(db_session: AsyncSession, store_id: str, username: str, roles) -> None:
    await SqlUserRepo(db_session).add(
        User(new_id(), store_id, username, await Argon2Hasher().hash(PASSWORD), tuple(roles))
    )


async def login(client: AsyncClient, username: str = "zara"):
    return await client.post("/api/auth/login", json={"username": username, "password": PASSWORD})


def set_cookie_headers(response) -> dict[str, str]:
    headers = response.headers.get_list("set-cookie")
    return {header.split("=", 1)[0]: header.lower() for header in headers}


async def test_login_sets_httponly_access_and_refresh_cookies_and_returns_the_user(
    client, store_id
):
    response = await login(client)
    assert response.status_code == 200
    assert response.json()["roles"] == ["owner"]
    assert response.json()["store_id"] == store_id
    cookies = set_cookie_headers(response)
    assert "httponly" in cookies["access_token"]
    assert "path=/api;" in cookies["access_token"]
    assert "samesite=lax" in cookies["access_token"]
    assert "httponly" in cookies["refresh_token"]
    assert "path=/api/auth" in cookies["refresh_token"]
    assert "secure" not in cookies["access_token"]


async def test_stored_password_is_an_argon2id_hash(client, store_id, db_session):
    stored = await db_session.scalar(
        select(UserRow.password_hash).where(UserRow.username == "zara")
    )
    assert stored.startswith("$argon2id$")


async def test_login_with_wrong_password_is_401_invalid_credentials(client, store_id):
    response = await client.post(
        "/api/auth/login", json={"username": "zara", "password": "wrong-password-x"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_credentials"
    assert "set-cookie" not in response.headers


async def test_me_returns_the_signed_in_user(client, store_id):
    await login(client)
    response = await client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["username"] == "zara"


async def test_me_without_cookie_is_401_not_signed_in(client, store_id):
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["code"] == "auth.not_signed_in"


async def test_expired_access_token_is_401_session_expired(client, store_id, clock):
    await login(client)
    clock.advance(timedelta(minutes=16))
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_expired"


async def test_refresh_rotates_cookies_and_old_refresh_token_is_rejected(client, store_id, clock):
    await login(client)
    old_refresh = client.cookies.get("refresh_token", path="/api/auth")
    clock.advance(timedelta(minutes=16))
    response = await client.post("/api/auth/refresh")
    assert response.status_code == 200
    new_refresh = client.cookies.get("refresh_token", path="/api/auth")
    assert new_refresh != old_refresh
    assert (await client.get("/api/auth/me")).status_code == 200
    client.cookies.clear()
    client.cookies.set("refresh_token", old_refresh, path="/api/auth")
    replay = await client.post("/api/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["code"] == "auth.session_expired"


async def test_logout_revokes_the_refresh_token_and_clears_cookies(client, store_id, db_session):
    await login(client)
    refresh_token = client.cookies.get("refresh_token", path="/api/auth")
    response = await client.post("/api/auth/logout")
    assert response.status_code == 204
    cookies = set_cookie_headers(response)
    assert "max-age=0" in cookies["access_token"]
    assert "max-age=0" in cookies["refresh_token"]
    revoked = await db_session.scalar(
        select(func.count()).where(RefreshTokenRow.revoked_at.is_not(None))
    )
    assert revoked == 1
    client.cookies.clear()
    client.cookies.set("refresh_token", refresh_token, path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 401


ROLE_MATRIX = [
    (role, path, allowed)
    for role in sorted(STAFF_ROLES)
    for path, allowed in (
        ("/api/_probe/admin", role in ADMIN_ROLES),
        ("/api/_probe/picker", role is Role.PICKER),
        ("/api/_probe/staff", True),
    )
]


@pytest.mark.parametrize(("role", "path", "allowed"), ROLE_MATRIX)
async def test_require_roles_allows_and_denies_each_role(
    client, store_id, db_session, role, path, allowed
):
    await add_user(db_session, store_id, f"sam-{role}", [role])
    await login(client, f"sam-{role}")
    response = await client.get(path)
    if allowed:
        assert response.status_code == 200
    else:
        assert response.status_code == 403
        assert response.json()["code"] == "auth.forbidden_role"


async def test_user_with_several_roles_passes_a_guard_for_any_of_them(client, store_id, db_session):
    await add_user(db_session, store_id, "ali", [Role.COURIER, Role.PICKER])
    await login(client, "ali")
    assert (await client.get("/api/_probe/picker")).status_code == 200
    assert (await client.get("/api/_probe/admin")).status_code == 403


async def test_guarded_route_without_cookie_is_401(client, store_id):
    response = await client.get("/api/_probe/staff")
    assert response.status_code == 401
    assert response.json()["code"] == "auth.not_signed_in"


async def test_seed_uses_env_owner_and_is_idempotent(application, db_session):
    settings = AppSettings(owner_username="Ali", owner_password=PASSWORD)
    for _ in range(2):
        ok = await seed_owner_safely(
            application.state.unit_of_work, application.state.auth_service, settings
        )
        assert ok
    store = await SqlStoreRepo(db_session).get_by_slug("main")
    owner = await SqlUserRepo(db_session).get_by_username(store.id, "ali")
    assert owner.roles == (Role.OWNER,)
    count = await db_session.scalar(select(func.count()).select_from(UserRow))
    assert count == 1


@pytest.mark.parametrize("password", ["", "short-pass1"])
async def test_seed_with_missing_or_short_password_logs_an_error_and_does_not_crash(
    application, db_session, caplog, password
):
    settings = AppSettings(owner_username="ali", owner_password=password)
    with caplog.at_level(logging.ERROR, logger="app.seed"):
        ok = await seed_owner_safely(
            application.state.unit_of_work, application.state.auth_service, settings
        )
    assert not ok
    assert "OWNER_PASSWORD" in caplog.text
    assert await db_session.scalar(select(func.count()).select_from(UserRow)) == 0


async def test_login_cookies_are_secure_when_app_env_is_production(
    migrated_database, db_session, clock
):
    settings = AppSettings(app_env="production", seed_on_startup=False)
    app = create_app(migrated_database, secret_key=SECRET, clock=clock, settings=settings)

    @asynccontextmanager
    async def test_unit_of_work() -> AsyncIterator[AsyncSession]:
        yield db_session
        await db_session.flush()

    app.state.unit_of_work = test_unit_of_work
    await app.state.auth_service(db_session).ensure_store_and_owner("zara", PASSWORD)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            response = await login(http)
    finally:
        await app.state.engine.dispose()
    assert response.status_code == 200
    cookies = set_cookie_headers(response)
    assert "secure" in cookies["access_token"]
    assert "secure" in cookies["refresh_token"]


async def test_deactivated_user_gets_401_from_me_and_refresh(client, store_id, db_session):
    await login(client)
    await db_session.execute(update(UserRow).values(active=False))
    me = await client.get("/api/auth/me")
    assert me.status_code == 401
    assert me.json()["code"] == "auth.session_expired"
    refreshed = await client.post("/api/auth/refresh")
    assert refreshed.status_code == 401
    assert refreshed.json()["code"] == "auth.session_expired"


async def test_conditional_revoke_succeeds_once_for_the_same_refresh_token(
    client, store_id, db_session, clock
):
    await login(client)
    token_id = await db_session.scalar(select(RefreshTokenRow.id))
    repo = SqlRefreshTokenRepo(db_session)
    assert await repo.revoke(token_id, clock.now()) is True
    assert await repo.revoke(token_id, clock.now()) is False


async def test_replayed_refresh_token_revokes_the_users_newer_token(client, store_id, db_session):
    await login(client)
    old_refresh = client.cookies.get("refresh_token", path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 200
    new_refresh = client.cookies.get("refresh_token", path="/api/auth")
    client.cookies.clear()
    client.cookies.set("refresh_token", old_refresh, path="/api/auth")
    replay = await client.post("/api/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["code"] == "auth.session_expired"
    live = await db_session.scalar(select(func.count()).where(RefreshTokenRow.revoked_at.is_(None)))
    assert live == 0
    client.cookies.clear()
    client.cookies.set("refresh_token", new_refresh, path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 401


async def test_refresh_tokens_carry_the_users_store_id(client, store_id, db_session):
    await login(client)
    assert await db_session.scalar(select(RefreshTokenRow.store_id)) == store_id


async def test_sixth_login_attempt_after_five_failures_is_429_too_many_attempts(
    client, store_id, clock
):
    for _ in range(5):
        response = await client.post(
            "/api/auth/login", json={"username": "zara", "password": "wrong-password-x"}
        )
        assert response.status_code == 401
    blocked = await login(client)
    assert blocked.status_code == 429
    assert blocked.json() == {
        "code": "auth.too_many_attempts",
        "message": blocked.json()["message"],
        "fields": None,
    }
    clock.advance(timedelta(minutes=15))
    assert (await login(client)).status_code == 200


async def test_replay_revocation_is_committed_by_the_real_unit_of_work(migrated_database: str):
    settings = AppSettings(app_env="test", seed_on_startup=False)
    app = create_app(migrated_database, secret_key=SECRET, settings=settings)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            owner = await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as client:
            await login(client)
            old_refresh = client.cookies.get("refresh_token", path="/api/auth")
            assert (await client.post("/api/auth/refresh")).status_code == 200
            client.cookies.clear()
            client.cookies.set("refresh_token", old_refresh, path="/api/auth")
            assert (await client.post("/api/auth/refresh")).status_code == 401
        async with AsyncSession(engine) as fresh:
            live = await fresh.scalar(
                select(func.count()).where(
                    RefreshTokenRow.user_id == owner.id, RefreshTokenRow.revoked_at.is_(None)
                )
            )
        assert live == 0
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(AuditLogRow))
            await cleanup.execute(delete(RefreshTokenRow))
            await cleanup.execute(delete(UserRow))
            await cleanup.execute(delete(StoreRow))
            await cleanup.commit()
        await engine.dispose()
