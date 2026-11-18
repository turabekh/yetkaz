from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.audit.entities import AuditContext, AuditCursor
from app.core.audit.service import encode_cursor
from app.infra.db.models import AuditLogRow, RefreshTokenRow, StoreRow, UserRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import PASSWORD, SECRET, add_user, login

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id


async def record(application, db_session, store_id, actor_id, action, entity, before, after):
    audit = application.state.audit_service(
        db_session, AuditContext(store_id, actor_id, None, "1.2.3.4")
    )
    return await audit.record(action, entity, "e1", before, after)


async def owner_id(db_session, store_id) -> str:
    return await db_session.scalar(
        select(UserRow.id).where(UserRow.store_id == store_id, UserRow.username == "zara")
    )


async def test_record_writes_a_row_in_the_same_transaction_with_all_fields(
    application, db_session, store_id
):
    actor = await owner_id(db_session, store_id)
    entry = await record(
        application,
        db_session,
        store_id,
        actor,
        "product.price_changed",
        "product",
        {"price": 100},
        {"price": 120},
    )
    row = await db_session.get(AuditLogRow, entry.id)
    assert (row.actor_id, row.action, row.entity, row.entity_id, row.ip) == (
        actor,
        "product.price_changed",
        "product",
        "e1",
        "1.2.3.4",
    )
    assert (row.before, row.after, row.impersonator_id) == ({"price": 100}, {"price": 120}, None)


async def test_admin_list_shows_usernames_and_filters_by_actor_action_entity_and_date(
    application, client, db_session, store_id, clock
):
    await add_user(db_session, store_id, "ali", [Role.ADMIN])
    actor = await owner_id(db_session, store_id)
    ali = await db_session.scalar(select(UserRow.id).where(UserRow.username == "ali"))
    await record(
        application, db_session, store_id, actor, "product.created", "product", None, {"n": 1}
    )
    clock.advance(timedelta(days=1))
    await record(
        application, db_session, store_id, ali, "setting.changed", "setting", {"v": 1}, {"v": 2}
    )
    assert (await login(client)).status_code == 200
    everything = (await client.get("/api/admin/audit")).json()
    assert [i["action"] for i in everything["items"]] == [
        "auth.login",
        "setting.changed",
        "product.created",
    ]
    assert everything["items"][1]["actor_username"] == "ali"
    assert everything["items"][1]["before"] == {"v": 1}
    assert everything["items"][1]["impersonator_username"] is None
    by_actor = (await client.get("/api/admin/audit", params={"actor_id": ali})).json()
    assert [i["action"] for i in by_actor["items"]] == ["setting.changed"]
    by_action = (await client.get("/api/admin/audit", params={"action": "product.created"})).json()
    assert [i["entity"] for i in by_action["items"]] == ["product"]
    by_entity = (await client.get("/api/admin/audit", params={"entity": "setting"})).json()
    assert [i["action"] for i in by_entity["items"]] == ["setting.changed"]
    by_date = (
        await client.get(
            "/api/admin/audit", params={"date_from": "2026-01-01", "date_to": "2026-01-01"}
        )
    ).json()
    assert [i["action"] for i in by_date["items"]] == ["product.created"]


async def test_admin_list_pages_newest_first_with_next_cursor(
    application, client, db_session, store_id, clock
):
    actor = await owner_id(db_session, store_id)
    for n in range(3):
        await record(application, db_session, store_id, actor, f"a.{n}", "thing", None, None)
        clock.advance(timedelta(seconds=1))
    await login(client)
    first = (await client.get("/api/admin/audit", params={"limit": 2})).json()
    rest = (
        await client.get("/api/admin/audit", params={"limit": 2, "cursor": first["next_cursor"]})
    ).json()
    actions = [i["action"] for i in first["items"] + rest["items"]]
    assert actions == ["auth.login", "a.2", "a.1", "a.0"]
    assert rest["next_cursor"] is None


async def test_bad_cursor_and_reversed_dates_return_dotted_error_codes(client, store_id):
    await login(client)
    bad = await client.get("/api/admin/audit", params={"cursor": "%%%"})
    assert (bad.status_code, bad.json()["code"]) == (422, "audit.invalid_cursor")
    reversed_range = await client.get(
        "/api/admin/audit", params={"date_from": "2026-01-02", "date_to": "2026-01-01"}
    )
    assert reversed_range.json()["code"] == "audit.invalid_date_range"


async def test_facets_list_distinct_actions_entities_and_actors(client, store_id):
    await login(client)
    facets = (await client.get("/api/admin/audit/facets")).json()
    assert facets["actions"] == ["auth.login"]
    assert facets["entities"] == ["user"]
    assert [a["username"] for a in facets["actors"]] == ["zara"]


async def test_non_admin_staff_are_denied_the_audit_log(client, db_session, store_id):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    for path in ("/api/admin/audit", "/api/admin/audit/facets"):
        response = await client.get(path)
        assert (response.status_code, response.json()["code"]) == (403, "auth.forbidden_role")
    client.cookies.clear()
    assert (await client.get("/api/admin/audit")).status_code == 401


async def test_login_and_logout_through_the_api_are_recorded_with_ip(client, db_session, store_id):
    await login(client)
    await client.post("/api/auth/logout")
    rows = (await db_session.scalars(select(AuditLogRow).order_by(AuditLogRow.created_at))).all()
    assert [r.action for r in rows] == ["auth.login", "auth.logout"]
    assert all(r.ip == "127.0.0.1" for r in rows)


async def test_failed_login_audit_row_is_committed_by_the_real_unit_of_work(migrated_database):
    settings = AppSettings(app_env="test", seed_on_startup=False)
    app = create_app(migrated_database, secret_key=SECRET, settings=settings)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            response = await http.post(
                "/api/auth/login", json={"username": "zara", "password": "wrong-password-x"}
            )
            assert response.status_code == 401
        async with AsyncSession(engine) as fresh:
            rows = (await fresh.scalars(select(AuditLogRow))).all()
        assert [(r.action, r.after["reason"]) for r in rows] == [
            ("auth.login_failed", "wrong_password")
        ]
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(AuditLogRow))
            await cleanup.execute(delete(RefreshTokenRow))
            await cleanup.execute(delete(UserRow))
            await cleanup.execute(delete(StoreRow))
            await cleanup.commit()
        await engine.dispose()


async def test_date_filter_uses_tashkent_days_for_a_row_written_late_in_the_utc_evening(
    application, client, db_session, store_id, clock
):
    clock.at = datetime(2026, 3, 9, 21, 0, tzinfo=UTC)
    await login(client)
    actor = await owner_id(db_session, store_id)
    await record(application, db_session, store_id, actor, "a.late", "thing", None, None)
    day_n = {"action": "a.late", "date_from": "2026-03-10", "date_to": "2026-03-10"}
    day_before = {"action": "a.late", "date_from": "2026-03-09", "date_to": "2026-03-09"}
    found = (await client.get("/api/admin/audit", params=day_n)).json()
    missed = (await client.get("/api/admin/audit", params=day_before)).json()
    assert [i["action"] for i in found["items"]] == ["a.late"]
    assert missed["items"] == []


async def test_non_uuid_actor_id_and_cursor_id_are_validation_errors_not_500(client, store_id):
    await login(client)
    bad_actor = await client.get("/api/admin/audit", params={"actor_id": "zara"})
    assert (bad_actor.status_code, bad_actor.json()["code"]) == (422, "validation.failed")
    cursor = encode_cursor(AuditCursor(datetime(2026, 1, 1, tzinfo=UTC), "not-a-uuid"))
    bad_cursor = await client.get("/api/admin/audit", params={"cursor": cursor})
    assert (bad_cursor.status_code, bad_cursor.json()["code"]) == (422, "audit.invalid_cursor")


async def test_rows_sharing_one_instant_page_without_gaps_or_duplicates(
    application, client, db_session, store_id
):
    await login(client)
    actor = await owner_id(db_session, store_id)
    for _ in range(5):
        await record(application, db_session, store_id, actor, "a.tie", "thing", None, None)
    params = {"action": "a.tie", "limit": 2}
    seen: list[str] = []
    while True:
        page = (await client.get("/api/admin/audit", params=params)).json()
        seen += [i["id"] for i in page["items"]]
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    assert len(seen) == 5
    assert len(set(seen)) == 5
