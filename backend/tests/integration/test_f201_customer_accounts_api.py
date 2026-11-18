import re
from dataclasses import replace

import pytest
from sqlalchemy import select, text

from app.core.accounts.entities import Role, User
from app.core.accounts.errors import PhoneTaken
from app.core.ids import new_id
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow
from app.infra.db.repos.accounts import SqlUserRepo
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007

application = f007.application
client = f007.client
clock = f007.clock
store_id = f007.store_id
login = f007.login
set_cookie_headers = f007.set_cookie_headers

CUSTOMER_PASSWORD = "sam-pass1"
SELF_SERVICE = {"/api/admin/impersonate/stop"}
REGISTER = {
    "phone": "+998 90 123 45 67",
    "password": CUSTOMER_PASSWORD,
    "full_name": "Sam",
    "locale": "ru",
}


async def register(client, **overrides):
    return await client.post("/api/auth/customer/register", json={**REGISTER, **overrides})


async def test_customer_registers_without_a_code_and_gets_session_cookies(client, store_id):
    response = await register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["roles"] == ["customer"]
    assert body["phone"] == "+998901234567"
    assert body["full_name"] == "Sam"
    assert body["locale"] == "ru"
    assert body["username"] is None
    assert body["impersonator"] is None
    cookies = set_cookie_headers(response)
    assert "httponly" in cookies["access_token"]
    assert "path=/api/auth" in cookies["refresh_token"]
    me = await client.get("/api/auth/me")
    assert me.json() == body


async def test_customer_signs_in_refreshes_and_signs_out(client, store_id):
    await register(client)
    client.cookies.clear()
    response = await client.post(
        "/api/auth/customer/login", json={"phone": "901234567", "password": CUSTOMER_PASSWORD}
    )
    assert response.status_code == 200
    assert response.json()["roles"] == ["customer"]
    refreshed = await client.post("/api/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["phone"] == "+998901234567"
    assert (await client.post("/api/auth/logout")).status_code == 204
    client.cookies.clear()
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_register_with_a_taken_phone_is_409_phone_taken(client, store_id):
    await register(client)
    response = await register(client, phone="998901234567", full_name="Zara")
    assert response.status_code == 409
    assert response.json()["code"] == "account.phone_taken"


async def test_database_constraint_rejects_a_second_customer_with_the_same_phone(
    db_session, store_id
):
    repo = SqlUserRepo(db_session)
    for name in ("Sam", "Zara"):
        user = User(new_id(), store_id, None, "x", (Role.CUSTOMER,), phone="+998901234567")
        user.full_name = name
        if name == "Sam":
            await repo.add(user)
        else:
            with pytest.raises(PhoneTaken):
                await repo.add(user)


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"password": "short"}, "account.password_weak"),
        ({"phone": "+7 901 234 56 78"}, "account.phone_invalid"),
    ],
)
async def test_register_rejects_weak_password_and_bad_phone(client, store_id, overrides, code):
    response = await register(client, **overrides)
    assert response.status_code == 422
    assert response.json()["code"] == code


async def test_customer_login_wrong_password_is_401_invalid_credentials(client, store_id):
    await register(client)
    response = await client.post(
        "/api/auth/customer/login", json={"phone": "901234567", "password": "wrong-one"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_credentials"


async def test_customer_login_with_an_unknown_phone_is_401_and_staff_login_refuses_customer(
    client, store_id, db_session
):
    await register(client)
    staff_by_phone = await client.post(
        "/api/auth/customer/login", json={"phone": "907654321", "password": "zara-strong-pass-1"}
    )
    assert staff_by_phone.status_code == 401
    customer_as_staff = await client.post(
        "/api/auth/login", json={"username": "+998901234567", "password": CUSTOMER_PASSWORD}
    )
    assert customer_as_staff.status_code == 401


async def test_profile_update_sets_name_and_locale(client, store_id, db_session):
    await register(client)
    response = await client.patch(
        "/api/auth/me/profile", json={"full_name": "Sam Lee", "locale": "uz"}
    )
    assert response.status_code == 200
    assert (response.json()["full_name"], response.json()["locale"]) == ("Sam Lee", "uz")
    actions = await db_session.scalars(select(AuditLogRow.action))
    assert {"account.register", "account.profile"} <= set(actions)


def guarded_routes(application) -> list[tuple[str, str]]:
    routes = []
    for template, operations in application.openapi()["paths"].items():
        if not template.startswith(("/api/admin", "/api/staff")) or template in SELF_SERVICE:
            continue
        path = re.sub(r"\{[^}]+\}", new_id(), template)
        routes.extend((method.upper(), path) for method in sorted(operations))
    return routes


async def test_customer_gets_403_on_every_admin_and_staff_route(application, client, store_id):
    await register(client)
    routes = guarded_routes(application)
    families = {path.split("/")[3] for _, path in routes if path.startswith("/api/admin")}
    assert {"staff", "products", "audit", "settings", "flags"} <= families
    assert any(path.startswith("/api/staff") for _, path in routes)
    allowed = []
    for method, path in routes:
        response = await client.request(method, path, json={})
        if response.status_code != 403:
            allowed.append((method, path, response.status_code))
    assert allowed == []


async def test_admin_lists_staff_without_customers_and_may_view_as_a_customer(
    client, store_id, db_session
):
    customer_id = (await register(client)).json()["id"]
    client.cookies.clear()
    await login(client)
    staff = await client.get("/api/admin/staff")
    assert customer_id not in [row["id"] for row in staff.json()["items"]]
    started = await client.post(f"/api/admin/impersonate/{customer_id}")
    assert started.status_code == 200
    me = (await client.get("/api/auth/me")).json()
    assert me["roles"] == ["customer"]
    assert me["impersonator"]["username"] == "zara"
    assert (await client.get("/api/admin/staff")).status_code == 403


async def test_customer_login_with_a_staff_members_phone_and_right_password_is_401(
    client, store_id, db_session
):
    await db_session.execute(
        text("UPDATE users SET phone = '+998907654321' WHERE store_id = :s AND username = 'zara'"),
        {"s": store_id},
    )
    response = await client.post(
        "/api/auth/customer/login", json={"phone": "907654321", "password": f007.PASSWORD}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_credentials"


async def test_register_is_429_after_ten_attempts_from_one_ip_counting_failures(client, store_id):
    for n in range(9):
        assert (await register(client, phone=f"90123{n:04d}", password="short")).status_code == 422
    assert (await register(client)).status_code == 201
    blocked = await register(client, phone="901239999")
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "auth.too_many_attempts"


@pytest.fixture
async def committed_auth(migrated_database, db_engine):
    application = create_app(
        migrated_database,
        secret_key=f007.SECRET,
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    slug = f"f201-{new_id()}"

    def service(session):
        return replace(application.state.auth_service(session), store_slug=slug)

    async with unit_of_work() as session:
        store_id = (await service(session).ensure_store_and_owner("zara", f007.PASSWORD)).store_id
    yield unit_of_work, service
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in ("refresh_tokens", "audit_log", "users"):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})
    await application.state.engine.dispose()


async def test_registered_customer_can_sign_in_after_the_register_commit(committed_auth):
    unit_of_work, service = committed_auth
    async with unit_of_work() as session:
        registered = await service(session).register_customer(
            "901234567", CUSTOMER_PASSWORD, "Sam", "ru", "1.2.3.4"
        )
    async with unit_of_work() as session:
        session_out = await service(session).login_customer(
            "+998 90 123 45 67", CUSTOMER_PASSWORD, "1.2.3.4"
        )
    assert session_out.user.id == registered.user.id
    assert session_out.user.roles == (Role.CUSTOMER,)
    async with unit_of_work() as session:
        actions = set(
            await session.scalars(
                select(AuditLogRow.action).where(AuditLogRow.store_id == registered.user.store_id)
            )
        )
    assert {"account.register", "auth.login"} <= actions
