from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.clock import FixedClock
from app.infra.db.models import AuditLogRow, ConfigValueRow, RefreshTokenRow, StoreRow, UserRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login, set_cookie_headers

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

SECRET_VALUE = "999:very-secret-bot-token"


def items_by_key(response) -> dict[str, dict]:
    return {item["key"]: item for item in response.json()["items"]}


async def test_list_returns_every_registered_setting_with_default_and_value(client, store_id):
    await login(client)
    response = await client.get("/api/admin/settings")
    assert response.status_code == 200
    items = items_by_key(response)
    item = items["order.min_total"]
    assert (item["group"], item["type"], item["default"], item["value"]) == ("orders", "int", 0, 0)
    assert (item["min"], item["overridden"], item["updated_by_username"]) == (0, False, None)
    assert items["store.time_zone"]["options"] == ["Asia/Tashkent"]


async def test_put_overrides_in_database_and_shows_who_changed_it(client, db_session, store_id):
    await login(client)
    response = await client.put("/api/admin/settings/order.min_total", json={"value": 25000})
    assert response.status_code == 200
    body = response.json()
    assert (body["value"], body["overridden"], body["updated_by_username"]) == (25000, True, "zara")
    assert body["updated_at"] is not None
    row = await db_session.scalar(select(ConfigValueRow).where(ConfigValueRow.store_id == store_id))
    assert (row.key, row.value) == ("order.min_total", 25000)


async def test_delete_resets_to_default_and_removes_the_override(client, db_session, store_id):
    await login(client)
    await client.put("/api/admin/settings/order.min_total", json={"value": 25000})
    response = await client.delete("/api/admin/settings/order.min_total")
    assert response.status_code == 200
    assert (response.json()["value"], response.json()["overridden"]) == (0, False)
    assert await db_session.scalar(select(ConfigValueRow.id)) is None


async def test_invalid_value_returns_code_and_fields_keyed_by_setting(client, store_id):
    await login(client)
    response = await client.put("/api/admin/settings/order.min_total", json={"value": -5})
    assert response.status_code == 422
    assert response.json()["code"] == "settings.out_of_range"
    assert response.json()["fields"] == {"order.min_total": "out_of_range"}
    wrong = await client.put("/api/admin/settings/order.min_total", json={"value": "5"})
    assert wrong.json()["fields"] == {"order.min_total": "invalid_type"}


async def test_unknown_key_returns_404_unknown_key(client, store_id):
    await login(client)
    response = await client.put("/api/admin/settings/nope.missing", json={"value": 1})
    assert (response.status_code, response.json()["code"]) == (404, "settings.unknown_key")


async def test_platform_secret_shows_only_is_set_and_never_the_value(client, store_id, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", SECRET_VALUE)
    monkeypatch.delenv("AISHA_API_KEY", raising=False)
    await login(client)
    response = await client.get("/api/admin/settings")
    assert SECRET_VALUE not in response.text
    items = items_by_key(response)
    key = items["voice.elevenlabs_api_key"]
    assert (key["secret"], key["is_set"], key["value"], key["hint"]) == (True, True, None, None)
    assert (key["read_only"], key["default"], key["scope"]) == (True, None, "platform")
    assert items["voice.aisha_api_key"]["is_set"] is False


async def test_put_and_delete_on_a_platform_secret_are_refused(client, store_id, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", SECRET_VALUE)
    await login(client)
    put = await client.put("/api/admin/settings/voice.elevenlabs_api_key", json={"value": "x"})
    delete = await client.delete("/api/admin/settings/voice.elevenlabs_api_key")
    for response in (put, delete):
        assert response.status_code == 422
        assert response.json()["code"] == "settings.secret_read_only"
        assert SECRET_VALUE not in response.text


async def test_shop_secret_is_write_only_with_a_hint_and_can_be_cleared(client, store_id):
    token = "123456789:" + "Q" * 31 + "a1b2"
    await login(client)
    put = await client.put("/api/admin/settings/telegram.bot_token", json={"value": f" {token} "})
    assert put.status_code == 200
    assert token not in put.text
    body = put.json()
    assert (body["value"], body["is_set"], body["source"], body["hint"]) == (
        None,
        True,
        "shop",
        "\u2026a1b2",
    )
    assert (body["scope"], body["read_only"], body["secret"]) == ("shop", False, True)
    listed = await client.get("/api/admin/settings")
    audit = await client.get("/api/admin/audit")
    assert token not in listed.text
    assert token not in audit.text
    assert "settings.update" in audit.text
    cleared = await client.delete("/api/admin/settings/telegram.bot_token")
    assert cleared.status_code == 200
    assert cleared.json()["source"] != "shop"


async def test_a_malformed_bot_token_is_refused_with_field_code_invalid(client, store_id):
    await login(client)
    response = await client.put("/api/admin/settings/telegram.bot_token", json={"value": "nope"})
    assert response.status_code == 422
    assert response.json()["fields"] == {"telegram.bot_token": "invalid"}


async def test_shop_id_setting_is_stored_plainly_and_shown(client, store_id):
    await login(client)
    put = await client.put("/api/admin/settings/telegram.bot_username", json={"value": "ali_bot"})
    assert (put.json()["value"], put.json()["source"], put.json()["read_only"]) == (
        "ali_bot",
        "shop",
        False,
    )


async def test_change_is_audit_logged_with_before_and_after(client, db_session, store_id):
    await login(client)
    await client.put("/api/admin/settings/auth.refresh_ttl_days", json={"value": 7})
    await client.delete("/api/admin/settings/auth.refresh_ttl_days")
    rows = (
        await db_session.scalars(
            select(AuditLogRow)
            .where(AuditLogRow.entity == "setting")
            .order_by(AuditLogRow.created_at, AuditLogRow.action.desc())
        )
    ).all()
    assert [(r.action, r.entity_id, r.before["value"], r.after["value"]) for r in rows] == [
        ("settings.update", "auth.refresh_ttl_days", 30, 7),
        ("settings.reset", "auth.refresh_ttl_days", 7, 30),
    ]
    assert all(r.actor_id is not None for r in rows)


async def test_non_admin_roles_cannot_read_or_change_settings(client, db_session, store_id):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await client.get("/api/admin/settings")).status_code == 403
    put = await client.put("/api/admin/settings/order.min_total", json={"value": 1})
    assert put.status_code == 403


async def test_access_ttl_change_applies_to_the_next_login_without_restart(client, store_id):
    first = await login(client)
    assert "max-age=900" in set_cookie_headers(first)["access_token"]
    await client.put("/api/admin/settings/auth.access_ttl_minutes", json={"value": 60})
    await client.put("/api/admin/settings/auth.refresh_ttl_days", json={"value": 2})
    second = await login(client)
    cookies = set_cookie_headers(second)
    assert "max-age=3600" in cookies["access_token"]
    assert "max-age=172800" in cookies["refresh_token"]


async def test_throttle_limit_change_applies_to_the_next_login_without_restart(client, store_id):
    await login(client)
    await client.put("/api/admin/settings/auth.login_max_failures_per_username", json={"value": 1})
    wrong = {"username": "ali", "password": "wrong-password-123"}
    assert (await client.post("/api/auth/login", json=wrong)).status_code == 401
    blocked = await client.post("/api/auth/login", json=wrong)
    assert (blocked.status_code, blocked.json()["code"]) == (429, "auth.too_many_attempts")


async def test_setting_change_is_committed_by_the_real_unit_of_work(migrated_database: str):
    app = create_app(
        migrated_database,
        secret_key=f007.SECRET,
        clock=FixedClock(),
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    engine = app.state.engine
    key = "auth.access_ttl_minutes"
    try:
        async with app.state.unit_of_work() as session:
            owner = await app.state.auth_service(session).ensure_store_and_owner(
                "zara", f007.PASSWORD
            )
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            await login(http)
            put = await http.put(f"/api/admin/settings/{key}", json={"value": 45})
            assert put.status_code == 200
            async with AsyncSession(engine) as fresh:
                row = await fresh.scalar(
                    select(ConfigValueRow).where(
                        ConfigValueRow.store_id == owner.store_id, ConfigValueRow.key == key
                    )
                )
                audit = await fresh.scalar(
                    select(AuditLogRow).where(AuditLogRow.action == "settings.update")
                )
            assert (row.value, row.updated_by) == (45, owner.id)
            assert (audit.entity_id, audit.after) == (key, {"key": key, "value": 45})
            second = await login(http)
            assert "max-age=2700" in set_cookie_headers(second)["access_token"]
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(ConfigValueRow))
            await cleanup.execute(delete(AuditLogRow))
            await cleanup.execute(delete(RefreshTokenRow))
            await cleanup.execute(delete(UserRow))
            await cleanup.execute(delete(StoreRow))
            await cleanup.commit()
        await engine.dispose()
