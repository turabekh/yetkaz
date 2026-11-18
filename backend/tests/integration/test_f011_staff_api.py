import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role, User
from app.core.accounts.errors import UsernameTaken
from app.core.ids import new_id
from app.infra.db.models import AuditLogRow, RefreshTokenRow, StoreRow, UserRow
from app.infra.db.repos.accounts import SqlUserRepo
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import PASSWORD, SECRET, add_user, login

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

NEW_PASSWORD = "brand-new-pass-22"


async def user_id(db_session: AsyncSession, username: str) -> str:
    return await db_session.scalar(select(UserRow.id).where(UserRow.username == username))


async def audit_rows(db_session: AsyncSession, action: str) -> list[AuditLogRow]:
    rows = await db_session.scalars(select(AuditLogRow).where(AuditLogRow.action == action))
    return list(rows)


async def create(client: AsyncClient, username: str = "ali", roles=("picker",), **extra):
    body = {"username": username, "password": PASSWORD, "roles": list(roles), **extra}
    return await client.post("/api/admin/staff", json=body)


async def test_list_shows_staff_fields_and_never_the_password_hash(client, store_id):
    await login(client)
    response = await client.get("/api/admin/staff")
    assert response.status_code == 200
    [item] = response.json()["items"]
    assert set(item) == {
        "id",
        "username",
        "roles",
        "active",
        "locale",
        "created_at",
        "updated_at",
    }
    assert (item["username"], item["roles"], item["active"]) == ("zara", ["owner"], True)
    assert "argon2" not in response.text


async def test_create_returns_201_user_and_writes_audit_row(client, store_id, db_session):
    await login(client)
    response = await create(client, " Ali ", ("operator", "picker"), locale="ru")
    assert response.status_code == 201
    body = response.json()
    assert (body["username"], body["roles"], body["locale"]) == (
        "ali",
        ["operator", "picker"],
        "ru",
    )
    assert "password" not in response.text
    [row] = await audit_rows(db_session, "staff.create")
    assert row.entity_id == body["id"]
    assert row.actor_id == await user_id(db_session, "zara")
    assert row.after == {
        "username": "ali",
        "roles": ["operator", "picker"],
        "active": True,
        "locale": "ru",
    }
    assert (await login(client, "ali")).status_code == 200


async def test_create_duplicate_username_any_case_is_409_username_taken(client, store_id):
    await login(client)
    await create(client)
    response = await create(client, "ALI")
    assert response.status_code == 409
    assert response.json()["code"] == "staff.username_taken"
    assert response.json()["fields"] == {"username": "taken"}


async def test_create_with_bad_input_returns_stable_codes(client, store_id):
    await login(client)
    short = await client.post(
        "/api/admin/staff", json={"username": "ali", "password": "short", "roles": ["picker"]}
    )
    assert (short.status_code, short.json()["code"]) == (422, "auth.password_too_short")
    none = await create(client, roles=())
    assert (none.status_code, none.json()["code"]) == (422, "staff.no_roles")
    bad_name = await create(client, "a b")
    assert (bad_name.status_code, bad_name.json()["code"]) == (422, "staff.invalid_username")
    bad_role = await create(client, roles=("boss",))
    assert (bad_role.status_code, bad_role.json()["code"]) == (422, "validation.failed")


async def test_set_roles_updates_user_and_audits_before_after(client, store_id, db_session):
    await login(client)
    created = (await create(client)).json()
    response = await client.put(
        f"/api/admin/staff/{created['id']}/roles", json={"roles": ["courier", "picker"]}
    )
    assert response.status_code == 200
    assert response.json()["roles"] == ["picker", "courier"]
    [row] = await audit_rows(db_session, "staff.roles")
    assert (row.before["roles"], row.after["roles"]) == (["picker"], ["picker", "courier"])


async def test_password_reset_revokes_refresh_tokens_and_new_password_signs_in(
    client, store_id, db_session
):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client, "ali")
    ali_refresh = client.cookies.get("refresh_token", path="/api/auth")
    client.cookies.clear()
    await login(client)
    ali = await user_id(db_session, "ali")
    response = await client.post(
        f"/api/admin/staff/{ali}/password", json={"password": NEW_PASSWORD}
    )
    assert response.status_code == 200
    assert NEW_PASSWORD not in response.text
    [row] = await audit_rows(db_session, "staff.password_reset")
    assert NEW_PASSWORD not in str((row.before, row.after))
    client.cookies.clear()
    client.cookies.set("refresh_token", ali_refresh, path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 401
    client.cookies.clear()
    assert (await login(client, "ali")).status_code == 401
    ok = await client.post("/api/auth/login", json={"username": "ali", "password": NEW_PASSWORD})
    assert ok.status_code == 200


async def test_deactivated_user_cannot_sign_in_and_activate_restores(client, store_id, db_session):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    ali = await user_id(db_session, "ali")
    off = await client.post(f"/api/admin/staff/{ali}/deactivate")
    assert (off.status_code, off.json()["active"]) == (200, False)
    assert len(await audit_rows(db_session, "staff.deactivate")) == 1
    assert (await login(client, "ali")).status_code == 401
    on = await client.post(f"/api/admin/staff/{ali}/activate")
    assert (on.status_code, on.json()["active"]) == (200, True)
    assert len(await audit_rows(db_session, "staff.activate")) == 1
    assert (await login(client, "ali")).status_code == 200


async def test_admin_cannot_touch_owner_or_grant_owner(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client, "sam")
    zara = await user_id(db_session, "zara")
    ali = await user_id(db_session, "ali")
    owner_hit = await client.post(f"/api/admin/staff/{zara}/deactivate")
    assert (owner_hit.status_code, owner_hit.json()["code"]) == (403, "staff.forbidden_target")
    grant = await client.put(f"/api/admin/staff/{ali}/roles", json={"roles": ["owner"]})
    assert (grant.status_code, grant.json()["code"]) == (403, "staff.forbidden_target")
    fine = await client.put(f"/api/admin/staff/{ali}/roles", json={"roles": ["cashier"]})
    assert fine.status_code == 200


async def test_self_deactivate_is_409_and_last_owner_is_409(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await login(client, "sam")
    sam = await user_id(db_session, "sam")
    own = await client.post(f"/api/admin/staff/{sam}/deactivate")
    assert (own.status_code, own.json()["code"]) == (409, "staff.self_change")
    client.cookies.clear()
    await login(client)
    zara = await user_id(db_session, "zara")
    last = await client.put(f"/api/admin/staff/{zara}/roles", json={"roles": ["admin"]})
    assert (last.status_code, last.json()["code"]) == (409, "staff.last_owner")


async def test_staff_api_rejects_non_admins_and_bad_ids(client, store_id, db_session):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client, "ali")
    denied = await client.get("/api/admin/staff")
    assert (denied.status_code, denied.json()["code"]) == (403, "auth.forbidden_role")
    client.cookies.clear()
    await login(client)
    bad = await client.post("/api/admin/staff/not-a-uuid/deactivate")
    assert (bad.status_code, bad.json()["code"]) == (422, "validation.failed")
    missing = await client.post("/api/admin/staff/0190a0a0-0000-7000-8000-000000000000/activate")
    assert (missing.status_code, missing.json()["code"]) == (404, "staff.not_found")


async def test_create_is_committed_by_the_real_unit_of_work(migrated_database: str):
    settings = AppSettings(app_env="test", seed_on_startup=False)
    app = create_app(migrated_database, secret_key=SECRET, settings=settings)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as client:
            await login(client)
            assert (await create(client)).status_code == 201
            assert (await create(client)).status_code == 409
        async with AsyncSession(engine) as fresh:
            users = await fresh.scalar(
                select(func.count()).select_from(UserRow).where(UserRow.username == "ali")
            )
            audits = await fresh.scalar(
                select(func.count())
                .select_from(AuditLogRow)
                .where(AuditLogRow.action == "staff.create")
            )
        assert (users, audits) == (1, 1)
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(AuditLogRow))
            await cleanup.execute(delete(RefreshTokenRow))
            await cleanup.execute(delete(UserRow))
            await cleanup.execute(delete(StoreRow))
            await cleanup.commit()
        await engine.dispose()


async def wipe(engine) -> None:
    async with AsyncSession(engine) as cleanup:
        await cleanup.execute(delete(AuditLogRow))
        await cleanup.execute(delete(RefreshTokenRow))
        await cleanup.execute(delete(UserRow))
        await cleanup.execute(delete(StoreRow))
        await cleanup.commit()


def real_app(migrated_database: str):
    settings = AppSettings(app_env="test", seed_on_startup=False)
    return create_app(migrated_database, secret_key=SECRET, settings=settings)


@pytest.mark.parametrize(
    ("action", "body"),
    [("deactivate", None), ("password", {"password": NEW_PASSWORD})],
)
async def test_old_refresh_cookie_is_401_after_committed_deactivate_or_password_reset(
    migrated_database: str, action: str, body
):
    app = real_app(migrated_database)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as client:
            await login(client)
            picker = (await create(client)).json()
            client.cookies.clear()
            assert (await login(client, "ali")).status_code == 200
            picker_refresh = client.cookies.get("refresh_token", path="/api/auth")
            client.cookies.clear()
            await login(client)
            done = await client.post(f"/api/admin/staff/{picker['id']}/{action}", json=body)
            assert done.status_code == 200
            client.cookies.clear()
            client.cookies.set("refresh_token", picker_refresh, path="/api/auth")
            assert (await client.post("/api/auth/refresh")).status_code == 401
    finally:
        await wipe(engine)
        await engine.dispose()


async def test_active_owner_ids_with_lock_blocks_a_concurrent_owner_update(
    migrated_database: str,
):
    app = real_app(migrated_database)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            owner = await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        async with (
            AsyncSession(engine) as first,
            AsyncSession(engine) as second,
            first.begin(),
        ):
            locked = await SqlUserRepo(first).active_owner_ids(owner.store_id, lock=True)
            assert locked == [owner.id]
            await second.execute(text("SET LOCAL lock_timeout = '200ms'"))
            with pytest.raises(DBAPIError, match="lock timeout"):
                await second.execute(
                    update(UserRow).where(UserRow.id == owner.id).values(active=False)
                )
            await second.rollback()
        async with AsyncSession(engine) as fresh:
            ids = await SqlUserRepo(fresh).active_owner_ids(owner.store_id)
        assert ids == [owner.id]
    finally:
        await wipe(engine)
        await engine.dispose()


async def test_repo_add_with_duplicate_username_raises_username_taken(store_id, db_session):
    with pytest.raises(UsernameTaken):
        await SqlUserRepo(db_session).add(User(new_id(), store_id, "zara", "hash", (Role.PICKER,)))
