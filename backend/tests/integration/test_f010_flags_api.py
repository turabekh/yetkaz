from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.clock import FixedClock
from app.core.flags.registry import REGISTRY
from app.infra.db.models import AuditLogRow, FeatureFlagRow, RefreshTokenRow, StoreRow, UserRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id


def items_by_key(response) -> dict[str, dict]:
    return {item["key"]: item for item in response.json()["items"]}


async def test_admin_list_returns_every_flag_with_label_description_and_default(client, store_id):
    await login(client)
    response = await client.get("/api/admin/flags")
    assert response.status_code == 200
    item = items_by_key(response)["pay.click"]
    assert item["label"] == "Click payments"
    assert item["description"]
    assert (item["default"], item["enabled"], item["overridden"]) == (False, False, False)
    assert (item["updated_by_username"], item["updated_at"]) == (None, None)


async def test_put_toggles_a_flag_and_shows_the_last_change(client, db_session, store_id):
    await login(client)
    response = await client.put("/api/admin/flags/pay.click", json={"enabled": True})
    assert response.status_code == 200
    body = response.json()
    assert (body["enabled"], body["overridden"], body["updated_by_username"]) == (
        True,
        True,
        "zara",
    )
    assert body["updated_at"] is not None
    row = await db_session.scalar(select(FeatureFlagRow).where(FeatureFlagRow.store_id == store_id))
    assert (row.key, row.enabled) == ("pay.click", True)


async def test_delete_resets_the_flag_and_removes_the_override(client, db_session, store_id):
    await login(client)
    await client.put("/api/admin/flags/pay.click", json={"enabled": True})
    response = await client.delete("/api/admin/flags/pay.click")
    assert (response.json()["enabled"], response.json()["overridden"]) == (False, False)
    assert await db_session.scalar(select(FeatureFlagRow.id)) is None


async def test_toggle_is_audit_logged_with_before_and_after(client, db_session, store_id):
    await login(client)
    await client.put("/api/admin/flags/pos.enabled", json={"enabled": True})
    await client.delete("/api/admin/flags/pos.enabled")
    rows = (
        await db_session.scalars(
            select(AuditLogRow)
            .where(AuditLogRow.entity == "flag")
            .order_by(AuditLogRow.created_at, AuditLogRow.action.desc())
        )
    ).all()
    assert [(r.action, r.entity_id, r.before["enabled"], r.after["enabled"]) for r in rows] == [
        ("flags.update", "pos.enabled", False, True),
        ("flags.reset", "pos.enabled", True, False),
    ]
    assert all(r.actor_id is not None for r in rows)


async def test_unknown_flag_returns_404_unknown_key(client, store_id):
    await login(client)
    response = await client.put("/api/admin/flags/nope.missing", json={"enabled": True})
    assert (response.status_code, response.json()["code"]) == (404, "flags.unknown_key")
    assert response.json()["fields"] == {"nope.missing": "unknown_key"}


async def test_non_boolean_value_is_a_validation_error(client, store_id):
    await login(client)
    for body in ({"enabled": "yes"}, {"enabled": 1}, {}):
        response = await client.put("/api/admin/flags/pay.click", json=body)
        assert (response.status_code, response.json()["code"]) == (422, "validation.failed")


async def test_non_admin_roles_cannot_read_or_toggle_flags(client, db_session, store_id):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await client.get("/api/admin/flags")).status_code == 403
    put = await client.put("/api/admin/flags/pay.click", json={"enabled": True})
    assert put.status_code == 403
    assert (await client.delete("/api/admin/flags/pay.click")).status_code == 403


async def test_signed_out_admin_flag_routes_are_401(client, store_id):
    assert (await client.get("/api/admin/flags")).status_code == 401
    put = await client.put("/api/admin/flags/pay.click", json={"enabled": True})
    assert put.status_code == 401


async def test_public_flags_work_signed_out_and_return_only_booleans(client, store_id):
    await login(client)
    await client.put("/api/admin/flags/voice.app_mic", json={"enabled": True})
    client.cookies.clear()
    response = await client.get("/api/flags")
    assert response.status_code == 200
    assert list(response.json()) == ["flags"]
    flags = response.json()["flags"]
    assert flags["voice.app_mic"] is True
    assert flags["pay.click"] is False
    assert all(isinstance(value, bool) for value in flags.values())
    assert "Microphone" not in response.text


async def test_public_flags_before_store_setup_are_the_defaults(client):
    response = await client.get("/api/flags")
    assert response.status_code == 200
    flags = response.json()["flags"]
    assert flags == {key: definition.default for key, definition in REGISTRY.items()}
    assert flags["orders.enabled"] is True


async def test_flag_toggle_is_committed_by_the_real_unit_of_work(migrated_database: str):
    app = create_app(
        migrated_database,
        secret_key=f007.SECRET,
        clock=FixedClock(),
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    engine = app.state.engine
    key = "pay.payme"
    try:
        async with app.state.unit_of_work() as session:
            owner = await app.state.auth_service(session).ensure_store_and_owner(
                "zara", f007.PASSWORD
            )
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            await login(http)
            put = await http.put(f"/api/admin/flags/{key}", json={"enabled": True})
            assert put.status_code == 200
            async with AsyncSession(engine) as fresh:
                row = await fresh.scalar(
                    select(FeatureFlagRow).where(
                        FeatureFlagRow.store_id == owner.store_id, FeatureFlagRow.key == key
                    )
                )
                audit = await fresh.scalar(
                    select(AuditLogRow).where(AuditLogRow.action == "flags.update")
                )
            assert (row.enabled, row.updated_by) == (True, owner.id)
            assert (audit.entity_id, audit.after) == (key, {"key": key, "enabled": True})
            http.cookies.clear()
            public = await http.get("/api/flags")
            assert public.json()["flags"][key] is True
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(FeatureFlagRow))
            await cleanup.execute(delete(AuditLogRow))
            await cleanup.execute(delete(RefreshTokenRow))
            await cleanup.execute(delete(UserRow))
            await cleanup.execute(delete(StoreRow))
            await cleanup.commit()
        await engine.dispose()
