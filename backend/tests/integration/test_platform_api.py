from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.db.models import AuditLogRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration.test_f007_auth_api import PASSWORD, SECRET, login

pytest_plugins = ["tests.integration.test_f007_auth_api"]

BASE = "shops.test"
ADMIN_PASSWORD = "platform-strong-pass-1"
OWNER_PASSWORD = "sam-strong-pass-12"
NEW_PASSWORD = "sam-other-pass-123"
SHOP = {
    "slug": "bozor",
    "name": "Bozor",
    "owner_username": " Sam ",
    "owner_password": OWNER_PASSWORD,
    "domains": ["Bozor.Example.com"],
}


@pytest.fixture
def application(migrated_database: str, db_session: AsyncSession, clock) -> FastAPI:
    settings = AppSettings(app_env="test", seed_on_startup=False, platform_base_domain=BASE)
    app = create_app(migrated_database, secret_key=SECRET, clock=clock, settings=settings)

    @asynccontextmanager
    async def test_unit_of_work() -> AsyncIterator[AsyncSession]:
        yield db_session
        await db_session.flush()

    app.state.unit_of_work = test_unit_of_work
    return app


def on_host(application: FastAPI, host: str) -> AsyncClient:
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    return AsyncClient(transport=transport, base_url=f"http://{host}")


@pytest.fixture
async def admin(application, db_session, client, store_id) -> AsyncClient:
    assert await application.state.platform_service(db_session).ensure_admin(
        " Root ", ADMIN_PASSWORD
    )
    response = await platform_login(client)
    assert response.status_code == 200
    return client


async def platform_login(client: AsyncClient, password: str = ADMIN_PASSWORD):
    return await client.post(
        "/api/platform/auth/login", json={"username": "ROOT", "password": password}
    )


async def owner_login(client: AsyncClient, password: str = OWNER_PASSWORD):
    return await client.post("/api/auth/login", json={"username": "sam", "password": password})


async def create_shop(admin: AsyncClient, **changes) -> dict:
    response = await admin.post("/api/platform/shops", json={**SHOP, **changes})
    assert response.status_code == 201, response.text
    return response.json()


async def audit_actions(db_session: AsyncSession, shop_id: str) -> list[str]:
    rows = await db_session.scalars(
        select(AuditLogRow.action).where(
            AuditLogRow.store_id == shop_id, AuditLogRow.action.like("platform.%")
        )
    )
    return sorted(rows)


async def test_login_sets_a_platform_cookie_and_me_and_logout_work(admin):
    assert (await admin.get("/api/platform/me")).json() == {"username": "root"}
    assert (await admin.post("/api/platform/auth/logout")).status_code == 204
    me = await admin.get("/api/platform/me")
    assert me.status_code == 401
    assert me.json()["code"] == "platform.auth_required"


async def test_platform_cookie_is_httponly_lax_and_scoped_to_the_platform_path(
    application, db_session, client
):
    await application.state.platform_service(db_session).ensure_admin("root", ADMIN_PASSWORD)
    header = (await platform_login(client)).headers["set-cookie"].lower()
    assert header.startswith("platform_token=")
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/api/platform" in header
    assert "max-age=43200" in header


async def test_wrong_password_is_401_bad_credentials_and_repeats_are_throttled(
    application, db_session, client
):
    await application.state.platform_service(db_session).ensure_admin("root", ADMIN_PASSWORD)
    first = await platform_login(client, "wrong-password-1")
    assert (first.status_code, first.json()["code"]) == (401, "platform.bad_credentials")
    codes = [(await platform_login(client, "wrong-password-1")).status_code for _ in range(30)]
    assert codes[-1] == 429
    assert (await platform_login(client)).status_code == 429


async def test_seeding_an_existing_admin_never_overwrites_the_password(
    application, db_session, client
):
    service = application.state.platform_service(db_session)
    assert await service.ensure_admin("root", ADMIN_PASSWORD)
    assert not await service.ensure_admin("ROOT", "another-long-password")
    assert (await platform_login(client)).status_code == 200


async def test_platform_cookie_is_not_a_shop_session_and_owner_cookie_is_not_a_platform_one(
    application, admin, store_id
):
    token = admin.cookies.get("platform_token")
    async with on_host(application, "t") as shop:
        shop.cookies.set("access_token", token)
        assert (await shop.get("/api/auth/me")).status_code == 401
    async with on_host(application, "t") as owner:
        assert (await login(owner)).status_code == 200
        owner.cookies.set("platform_token", owner.cookies.get("access_token"))
        refused = await owner.get("/api/platform/shops")
        assert (refused.status_code, refused.json()["code"]) == (401, "platform.auth_required")


async def test_platform_routes_answer_only_on_the_platform_host_when_it_is_set(application, admin):
    application.state.platform_host = "Platform.Shops.Test"
    elsewhere = await admin.get("/api/platform/me")
    assert (elsewhere.status_code, elsewhere.json()["code"]) == (404, "platform.not_here")
    assert (await platform_login(admin)).status_code == 404
    async with on_host(application, "platform.shops.test:443") as here:
        assert (await platform_login(here)).status_code == 200
        assert (await here.get("/api/platform/me")).status_code == 200


async def test_platform_routes_work_on_a_host_that_serves_no_shop(application, admin):
    application.state.tenant_resolver = lambda session: (_ for _ in ()).throw(AssertionError())
    assert (await admin.get("/api/platform/shops")).status_code == 200


async def test_created_shop_is_listed_first_with_owner_domains_default_host_and_counts(
    admin, store_id
):
    shop = await create_shop(admin)
    assert shop["slug"] == "bozor"
    assert shop["name"] == "Bozor"
    assert shop["active"] is True
    assert [domain["host"] for domain in shop["domains"]] == ["bozor.example.com"]
    assert shop["default_host"] == f"bozor.{BASE}"
    assert shop["owner_username"] == "sam"
    assert shop["counts"] == {"products": 0, "customers": 0, "orders_30d": 0}
    items = (await admin.get("/api/platform/shops")).json()["items"]
    assert items[0]["id"] == shop["id"]
    assert store_id in [item["id"] for item in items]


@pytest.mark.parametrize("host", [f"bozor.{BASE}", "bozor.example.com"])
async def test_new_owner_signs_in_on_the_shop_hosts_and_sees_an_empty_shop(
    application, admin, store_id, host
):
    shop = await create_shop(admin)
    async with on_host(application, host) as owner:
        signed_in = await owner_login(owner)
        assert signed_in.status_code == 200
        assert signed_in.json()["store_id"] == shop["id"]
        assert signed_in.json()["roles"] == ["owner"]
        staff = (await owner.get("/api/admin/staff")).json()
        assert [member["username"] for member in staff["items"]] == ["sam"]
        assert (await owner.get("/api/admin/products")).json()["items"] == []
        settings = (await owner.get("/api/admin/settings")).json()
        names = [item for item in settings["items"] if item["key"] == "store.name"]
        assert names[0]["value"] == "Bozor"


async def test_new_shop_host_refuses_shop_a_staff_and_shop_a_session(application, admin, store_id):
    await create_shop(admin)
    async with on_host(application, f"bozor.{BASE}") as other:
        assert (await login(other)).status_code == 401
    async with on_host(application, "t") as owner_a:
        assert (await login(owner_a)).status_code == 200
        token = owner_a.cookies.get("access_token")
    async with on_host(application, f"bozor.{BASE}") as other:
        other.cookies.set("access_token", token)
        assert (await other.get("/api/admin/staff")).status_code == 401


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"slug": "Bo"}, "slug"),
        ({"slug": "9bozor"}, "slug"),
        ({"slug": "bozor-"}, "slug"),
        ({"slug": "admin"}, "slug"),
        ({"slug": "main"}, "slug"),
        ({"name": "  "}, "name"),
        ({"owner_password": "short"}, "password"),
        ({"domains": ["not a host"]}, "host"),
        ({"domains": ["localhost"]}, "host"),
        ({"domains": [f"other.{BASE}"]}, "host"),
    ],
)
async def test_invalid_shop_input_is_422_with_the_field_and_writes_nothing(
    admin, store_id, changes, field
):
    before = len((await admin.get("/api/platform/shops")).json()["items"])
    response = await admin.post("/api/platform/shops", json={**SHOP, **changes})
    assert response.status_code == 422, response.text
    assert field in response.json()["fields"]
    assert len((await admin.get("/api/platform/shops")).json()["items"]) == before


async def test_taken_slug_and_taken_host_are_409(admin, store_id):
    await create_shop(admin)
    same_slug = await admin.post("/api/platform/shops", json={**SHOP, "domains": []})
    assert (same_slug.status_code, same_slug.json()["code"]) == (409, "platform.slug_taken")
    same_host = await admin.post("/api/platform/shops", json={**SHOP, "slug": "second"})
    assert (same_host.status_code, same_host.json()["code"]) == (409, "platform.host_taken")


async def test_unknown_shop_is_404_shop_not_found(admin):
    missing = "00000000-0000-7000-8000-000000000000"
    for response in (
        await admin.patch(f"/api/platform/shops/{missing}", json={"name": "X"}),
        await admin.patch("/api/platform/shops/not-a-uuid", json={"name": "X"}),
        await admin.post(f"/api/platform/shops/{missing}/domains", json={"host": "x.example.com"}),
        await admin.post(
            f"/api/platform/shops/{missing}/owner-password", json={"password": NEW_PASSWORD}
        ),
    ):
        assert (response.status_code, response.json()["code"]) == (404, "platform.shop_not_found")


async def test_platform_routes_need_a_platform_session(client, store_id):
    for response in (
        await client.get("/api/platform/shops"),
        await client.post("/api/platform/shops", json=SHOP),
    ):
        assert (response.status_code, response.json()["code"]) == (401, "platform.auth_required")


async def test_deactivated_shop_host_is_unknown_and_reactivating_brings_it_back(
    application, admin, store_id
):
    shop = await create_shop(admin)
    off = await admin.patch(f"/api/platform/shops/{shop['id']}", json={"active": False})
    assert off.status_code == 200
    assert off.json()["active"] is False
    async with on_host(application, f"bozor.{BASE}") as owner:
        gone = await owner_login(owner)
        assert (gone.status_code, gone.json()["code"]) == (404, "tenant.unknown_host")
        on = await admin.patch(f"/api/platform/shops/{shop['id']}", json={"active": True})
        assert on.json()["active"] is True
        assert (await owner_login(owner)).status_code == 200


async def test_renaming_a_shop_updates_the_name_and_the_store_name_setting(
    application, db_session, admin, store_id
):
    shop = await create_shop(admin)
    renamed = await admin.patch(f"/api/platform/shops/{shop['id']}", json={"name": "Yangi"})
    assert renamed.json()["name"] == "Yangi"
    settings = application.state.settings_service(db_session)
    assert await settings.get("store.name", shop["id"]) == "Yangi"


async def test_domain_added_serves_the_shop_and_removed_domain_stops(application, admin, store_id):
    shop = await create_shop(admin, domains=[])
    added = await admin.post(
        f"/api/platform/shops/{shop['id']}/domains", json={"host": "Dokon.Example.com:443"}
    )
    assert added.status_code == 201
    domain = added.json()["domains"][0]
    assert domain["host"] == "dokon.example.com"
    again = await admin.post(
        f"/api/platform/shops/{shop['id']}/domains", json={"host": "dokon.example.com"}
    )
    assert (again.status_code, again.json()["code"]) == (409, "platform.host_taken")
    async with on_host(application, "dokon.example.com") as owner:
        assert (await owner_login(owner)).json()["store_id"] == shop["id"]
    removed = await admin.delete(f"/api/platform/shops/{shop['id']}/domains/{domain['id']}")
    assert removed.status_code == 200
    assert removed.json()["domains"] == []
    async with on_host(application, "dokon.example.com") as owner:
        assert (await owner_login(owner)).status_code != 200


async def test_owner_password_reset_refuses_the_old_password_and_revokes_refresh_tokens(
    application, admin, store_id
):
    shop = await create_shop(admin)
    host = f"bozor.{BASE}"
    async with on_host(application, host) as owner:
        assert (await owner_login(owner)).status_code == 200
        reset = await admin.post(
            f"/api/platform/shops/{shop['id']}/owner-password", json={"password": NEW_PASSWORD}
        )
        assert reset.status_code == 204
        assert (await owner.post("/api/auth/refresh")).status_code == 401
    async with on_host(application, host) as owner:
        assert (await owner_login(owner)).status_code == 401
        assert (await owner_login(owner, NEW_PASSWORD)).status_code == 200
    async with on_host(application, "t") as owner_a:
        assert (await login(owner_a)).status_code == 200


async def test_every_platform_change_writes_an_audit_row_without_the_password(
    db_session, admin, store_id
):
    shop = await create_shop(admin, domains=[])
    base = f"/api/platform/shops/{shop['id']}"
    await admin.patch(base, json={"name": "Yangi"})
    added = await admin.post(f"{base}/domains", json={"host": "dokon.example.com"})
    await admin.delete(f"{base}/domains/{added.json()['domains'][0]['id']}")
    await admin.post(f"{base}/owner-password", json={"password": NEW_PASSWORD})
    assert await audit_actions(db_session, shop["id"]) == [
        "platform.domain_add",
        "platform.domain_remove",
        "platform.owner_password",
        "platform.shop_create",
        "platform.shop_update",
    ]
    rows = await db_session.scalars(
        select(AuditLogRow).where(
            AuditLogRow.store_id == shop["id"], AuditLogRow.action.like("platform.%")
        )
    )
    for row in rows:
        assert row.after["platform_admin"] == "root"
        assert OWNER_PASSWORD not in str(row.after)
        assert NEW_PASSWORD not in str(row.after)
        assert PASSWORD not in str(row.after)


async def test_platform_health_requires_the_platform_sign_in(application, client, store_id):
    assert (await client.get("/api/platform/health")).status_code == 401


async def test_platform_health_reports_global_worker_queue_and_shop_numbers(
    admin, db_session, store_id, clock
):
    from sqlalchemy import update

    from app.core.accounts.entities import Store
    from app.core.ids import new_id
    from app.core.jobs.entities import JobStatus, WorkerHeartbeat
    from app.core.jobs.service import JobsService
    from app.infra.db.models import JobRow
    from app.infra.db.repos.accounts import SqlStoreRepo
    from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo

    before = (await admin.get("/api/platform/health")).json()
    assert before["shops"]["active"] >= 1
    closed = Store(new_id(), "Closed", f"closed-{new_id()[-12:]}")
    stores = SqlStoreRepo(db_session)
    await stores.add(closed)
    await stores.set_active(closed.id, False)
    jobs = JobsService(SqlJobRepo(db_session), clock)
    await jobs.enqueue("system.noop", {}, store_id)
    await jobs.enqueue("system.noop", {}, closed.id)
    broken = await jobs.enqueue("system.noop", {}, closed.id)
    await db_session.execute(
        update(JobRow).where(JobRow.id == broken.id).values(status=JobStatus.FAILED.value)
    )
    await SqlHeartbeatRepo(db_session).beat(WorkerHeartbeat("test-health", clock.now(), 2, "v1"))
    response = await admin.get("/api/platform/health")
    assert response.status_code == 200
    after = response.json()
    assert after["worker"]["alive"] is True
    assert after["worker"]["last_seen"] is not None
    assert after["queue"]["pending"] == before["queue"]["pending"] + 2
    assert after["queue"]["failed"] == before["queue"]["failed"] + 1
    assert after["shops"] == {
        "active": before["shops"]["active"],
        "inactive": before["shops"]["inactive"] + 1,
    }
