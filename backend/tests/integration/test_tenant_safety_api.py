import pytest

from app.core.accounts.entities import Role
from app.core.tenancy.context import StoreNotBound, http_request, http_request_active
from app.core.tenancy.errors import UnknownHost
from app.core.tenancy.resolver import TenantCache, TenantResolver
from app.infra.db.repos.accounts import SqlStoreRepo
from tests.integration.conftest import HOST_B
from tests.integration.test_f007_auth_api import add_user, login

pytest_plugins = ["tests.integration.test_f007_auth_api"]


async def test_unbound_default_shop_lookup_raises_inside_a_request_and_works_outside(
    application, db_session, store_id
):
    storefront = application.state.storefront_service(db_session)
    flags = application.state.flags_service(db_session)
    auth = application.state.auth_service(db_session)
    assert await storefront.store_id() == store_id
    with http_request():
        with pytest.raises(StoreNotBound):
            await storefront.store_id()
        with pytest.raises(StoreNotBound):
            await flags.public()
        with pytest.raises(StoreNotBound):
            await auth.telegram_public()
        with pytest.raises(StoreNotBound):
            await auth.login("zara", "x")
        storefront.request_store_id = store_id
        assert await storefront.store_id() == store_id
    storefront.request_store_id = None
    assert await storefront.store_id() == store_id
    assert await flags.public()


async def test_every_http_request_runs_with_the_request_marker_set(application, client):
    async def probe() -> dict[str, bool]:
        return {"active": http_request_active.get()}

    application.router.add_api_route("/api/_probe/marker", probe)
    assert (await client.get("/api/_probe/marker")).json() == {"active": True}
    assert http_request_active.get() is False


async def test_login_lockout_on_host_a_does_not_block_the_same_username_on_host_b(
    db_session, client, client_b, store_b
):
    await add_user(db_session, store_b, "zara", [Role.OWNER])
    for _ in range(5):
        failed = await client.post(
            "/api/auth/login", json={"username": "zara", "password": "wrong-password"}
        )
        assert failed.status_code == 401
    assert (await login(client)).status_code == 429
    assert (await login(client_b)).status_code == 200


async def test_adding_a_domain_or_changing_active_clears_the_tenant_cache(db_session, store_b):
    cache = TenantCache(ttl=30)
    repo = SqlStoreRepo(db_session, cache)
    resolver = TenantResolver(repo, "", "", cache)
    assert await resolver.store_id(HOST_B) == store_b
    with pytest.raises(UnknownHost):
        await resolver.store_id("new.shop.test")
    await repo.add_domain(store_b, "new.shop.test")
    assert cache.entries == {}
    assert await resolver.store_id("new.shop.test") == store_b
    await repo.set_active(store_b, False)
    assert cache.entries == {}
    with pytest.raises(UnknownHost):
        await resolver.store_id(HOST_B)


async def test_public_delivery_zones_answer_for_the_shop_of_the_host(client, client_b):
    assert (await client.get("/api/public/delivery-zones")).status_code == 200
    on_b = await client_b.get("/api/public/delivery-zones")
    assert on_b.status_code == 200
    assert on_b.json()["items"] == []
