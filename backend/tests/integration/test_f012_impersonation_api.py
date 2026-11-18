from datetime import timedelta

from fastapi.routing import iter_route_contexts
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import refuse_while_impersonating
from app.core.accounts.entities import Role
from app.infra.db.models import AuditLogRow, UserRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import PASSWORD, add_user, login, set_cookie_headers
from tests.integration.test_f011_staff_api import real_app, wipe

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

NEW_PASSWORD = "brand-new-pass-22"


async def user_id(db_session: AsyncSession, username: str) -> str:
    return await db_session.scalar(select(UserRow.id).where(UserRow.username == username))


async def audit_rows(db_session: AsyncSession, action: str) -> list[AuditLogRow]:
    rows = await db_session.scalars(
        select(AuditLogRow).where(AuditLogRow.action == action).order_by(AuditLogRow.created_at)
    )
    return list(rows)


async def view_as(client: AsyncClient, target_id: str):
    return await client.post(f"/api/admin/impersonate/{target_id}")


async def test_owner_starts_viewing_as_picker_and_me_shows_target_with_impersonator(
    client, store_id, db_session
):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    ali = await user_id(db_session, "ali")
    started = await view_as(client, ali)
    assert started.status_code == 200
    assert started.json()["username"] == "ali"
    cookie = set_cookie_headers(started)["impersonation"]
    assert "httponly" in cookie
    assert "path=/api;" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=3600" in cookie
    me = (await client.get("/api/auth/me")).json()
    zara = await user_id(db_session, "zara")
    assert (me["username"], me["roles"]) == ("ali", ["picker"])
    assert me["impersonator"] == {"id": zara, "username": "zara"}
    [start] = await audit_rows(db_session, "impersonation.start")
    assert (start.actor_id, start.entity_id) == (zara, ali)


async def test_me_without_impersonation_has_null_impersonator(client, store_id):
    await login(client)
    assert (await client.get("/api/auth/me")).json()["impersonator"] is None


async def test_admin_viewing_as_picker_gets_picker_permissions(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client, "sam")
    await view_as(client, await user_id(db_session, "ali"))
    denied = await client.get("/api/admin/staff")
    assert (denied.status_code, denied.json()["code"]) == (403, "auth.forbidden_role")
    assert (await client.get("/api/_probe/picker")).status_code == 200


async def test_stop_clears_cookie_returns_to_own_identity_and_audits(client, store_id, db_session):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "ali"))
    stopped = await client.post("/api/admin/impersonate/stop")
    assert stopped.status_code == 204
    assert 'impersonation=""' in stopped.headers["set-cookie"]
    me = (await client.get("/api/auth/me")).json()
    assert (me["username"], me["impersonator"]) == ("zara", None)
    [stop] = await audit_rows(db_session, "impersonation.stop")
    assert (stop.actor_id, stop.impersonator_id) == (await user_id(db_session, "zara"), None)
    again = await client.post("/api/admin/impersonate/stop")
    assert (again.status_code, again.json()["code"]) == (409, "impersonation.not_active")


async def test_start_rules_map_to_http_codes(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    zara = await user_id(db_session, "zara")
    ali = await user_id(db_session, "ali")
    await login(client, "ali")
    picker = await view_as(client, zara)
    assert (picker.status_code, picker.json()["code"]) == (403, "impersonation.not_allowed")
    client.cookies.clear()
    await login(client, "sam")
    owner = await view_as(client, zara)
    assert (owner.status_code, owner.json()["code"]) == (403, "impersonation.owner_target")
    selfish = await view_as(client, await user_id(db_session, "sam"))
    assert (selfish.status_code, selfish.json()["code"]) == (409, "impersonation.self")
    missing = await view_as(client, "0190a0a0-0000-7000-8000-000000000000")
    assert (missing.status_code, missing.json()["code"]) == (404, "staff.not_found")
    assert (await view_as(client, ali)).status_code == 200
    twice = await view_as(client, ali)
    assert (twice.status_code, twice.json()["code"]) == (409, "impersonation.already_active")


async def test_inactive_target_is_409(client, store_id, db_session):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    ali = await user_id(db_session, "ali")
    await client.post(f"/api/admin/staff/{ali}/deactivate")
    response = await view_as(client, ali)
    assert (response.status_code, response.json()["code"]) == (409, "impersonation.inactive_target")


def cookie_deleted(response) -> bool:
    return 'impersonation=""' in set_cookie_headers(response).get("impersonation", "")


async def test_imp_cookie_alone_grants_nothing_and_foreign_cookie_ends_with_409(
    client, store_id, db_session
):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "ali"))
    imp = client.cookies.get("impersonation", path="/api")
    client.cookies.clear()
    client.cookies.set("impersonation", imp, path="/api")
    alone = await client.get("/api/auth/me")
    assert (alone.status_code, alone.json()["code"]) == (401, "auth.not_signed_in")
    await login(client, "sam")
    client.cookies.set("impersonation", imp, path="/api")
    foreign = await client.get("/api/auth/me")
    assert (foreign.status_code, foreign.json()) == (
        409,
        {"code": "impersonation.ended", "message": foreign.json()["message"], "fields": None},
    )
    assert cookie_deleted(foreign)


async def test_expired_imp_cookie_answers_409_ended_deletes_cookie_then_acts_as_actor(
    client, store_id, db_session, clock
):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "ali"))
    clock.advance(timedelta(minutes=61))
    assert (await client.post("/api/auth/refresh")).status_code == 200
    assert (await client.get("/api/health")).status_code == 200
    assert (await client.get("/api/flags")).status_code == 200
    expired = await client.get("/api/admin/staff")
    assert (expired.status_code, expired.json()["code"]) == (409, "impersonation.ended")
    assert expired.json()["fields"] is None
    assert cookie_deleted(expired)
    assert client.cookies.get("impersonation", path="/api") is None
    me = (await client.get("/api/auth/me")).json()
    assert (me["username"], me["impersonator"]) == ("zara", None)


async def test_deactivated_target_ends_impersonation_without_running_the_handler(
    client, store_id, db_session
):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    sam = await user_id(db_session, "sam")
    ali = await user_id(db_session, "ali")
    await view_as(client, sam)
    await db_session.execute(update(UserRow).where(UserRow.id == sam).values(active=False))
    ended = await client.post(f"/api/admin/staff/{ali}/deactivate")
    assert (ended.status_code, ended.json()["code"]) == (409, "impersonation.ended")
    assert cookie_deleted(ended)
    assert await audit_rows(db_session, "staff.deactivate") == []
    me = (await client.get("/api/auth/me")).json()
    assert (me["username"], me["impersonator"]) == ("zara", None)


async def test_login_while_impersonating_deletes_the_cookie_and_acts_as_the_owner(
    client, store_id, db_session
):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "ali"))
    client.cookies.delete("access_token", path="/api")
    again = await login(client)
    assert again.status_code == 200
    assert cookie_deleted(again)
    me = (await client.get("/api/auth/me")).json()
    assert (me["username"], me["impersonator"]) == ("zara", None)


async def test_refresh_keeps_an_active_impersonation(client, store_id, db_session):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "ali"))
    refreshed = await client.post("/api/auth/refresh")
    assert refreshed.status_code == 200
    assert "impersonation" not in set_cookie_headers(refreshed)
    me = (await client.get("/api/auth/me")).json()
    assert (me["username"], me["impersonator"]["username"]) == ("ali", "zara")


async def test_stop_without_active_impersonation_still_deletes_the_cookie(
    client, store_id, db_session, clock
):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "ali"))
    imp = client.cookies.get("impersonation", path="/api")
    clock.advance(timedelta(minutes=61))
    client.cookies.clear()
    await login(client)
    client.cookies.set("impersonation", imp, path="/api")
    stopped = await client.post("/api/admin/impersonate/stop")
    assert (stopped.status_code, stopped.json()["code"]) == (409, "impersonation.not_active")
    assert cookie_deleted(stopped)


async def test_password_reset_is_blocked_while_impersonating(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "sam"))
    ali = await user_id(db_session, "ali")
    response = await client.post(
        f"/api/admin/staff/{ali}/password", json={"password": NEW_PASSWORD}
    )
    assert (response.status_code, response.json()["code"]) == (403, "impersonation.blocked")
    assert await audit_rows(db_session, "staff.password_reset") == []


def depends_on(dependant, call) -> bool:
    return any(d.call is call or depends_on(d, call) for d in dependant.dependencies)


def test_every_password_and_payment_route_refuses_while_impersonating(application):
    guarded = [
        route
        for route in iter_route_contexts(application.routes)
        if route.path and ("/password" in route.path or "/payments" in route.path)
    ]
    assert guarded
    for route in guarded:
        assert depends_on(route.dependant, refuse_while_impersonating), route.path


async def test_impersonated_requests_are_audited_with_both_ids_including_service_rows(
    client, store_id, db_session
):
    await add_user(db_session, store_id, "sam", [Role.ADMIN])
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    zara = await user_id(db_session, "zara")
    sam = await user_id(db_session, "sam")
    await view_as(client, sam)
    assert (await client.get("/api/admin/staff")).status_code == 200
    ali = await user_id(db_session, "ali")
    assert (await client.post(f"/api/admin/staff/{ali}/deactivate")).status_code == 200
    requests = await audit_rows(db_session, "impersonation.request")
    assert [(r.actor_id, r.impersonator_id) for r in requests] == [(sam, zara), (sam, zara)]
    assert [r.after for r in requests] == [
        {"method": "GET", "path": "/api/admin/staff", "status": 200},
        {"method": "POST", "path": f"/api/admin/staff/{ali}/deactivate", "status": 200},
    ]
    [deactivate] = await audit_rows(db_session, "staff.deactivate")
    assert (deactivate.actor_id, deactivate.impersonator_id) == (sam, zara)


async def test_requests_without_impersonation_write_no_request_rows(client, store_id, db_session):
    await login(client)
    await client.get("/api/admin/staff")
    assert await audit_rows(db_session, "impersonation.request") == []


async def test_logout_while_impersonating_clears_session_and_impersonation_cookies(
    client, store_id, db_session
):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    await login(client)
    await view_as(client, await user_id(db_session, "ali"))
    response = await client.post("/api/auth/logout")
    assert response.status_code == 204
    cleared = set_cookie_headers(response)
    assert {"access_token", "refresh_token", "impersonation"} <= set(cleared)
    assert 'impersonation=""' in cleared["impersonation"]


async def test_failing_impersonated_request_still_commits_its_audit_row(migrated_database: str):
    app = real_app(migrated_database)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            await login(http)
            body = {"username": "sam", "password": PASSWORD, "roles": ["admin"]}
            sam = (await http.post("/api/admin/staff", json=body)).json()["id"]
            assert (await view_as(http, sam)).status_code == 200
            missing = "/api/admin/staff/0190a0a0-0000-7000-8000-000000000000/deactivate"
            assert (await http.post(missing)).status_code == 404
        async with AsyncSession(engine) as fresh:
            rows = list(
                await fresh.scalars(
                    select(AuditLogRow).where(AuditLogRow.action == "impersonation.request")
                )
            )
            zara = await fresh.scalar(select(UserRow.id).where(UserRow.username == "zara"))
        assert [(r.actor_id, r.impersonator_id, r.after["status"]) for r in rows] == [
            (sam, zara, 404)
        ]
    finally:
        await wipe(engine)
        await engine.dispose()
