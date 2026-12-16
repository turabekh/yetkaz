import pytest
from sqlalchemy import update

from app.core.accounts.entities import Store
from app.core.tenancy.errors import UnknownHost
from app.core.tenancy.resolver import TenantCache, TenantResolver, normalise_host
from app.infra.db.models import StoreRow
from app.infra.db.repos.accounts import SqlStoreRepo
from tests.integration.test_f007_auth_api import login
from tests.integration.test_f102_products_api import add_category
from tests.integration.test_f204_catalog_api import add_photo, add_product, receive

pytest_plugins = ["tests.integration.test_f007_auth_api"]

HOST_B = "b.shop.test"
PHONE = "+998901234567"
CUSTOMER = {"phone": PHONE, "password": "ali-pass-123", "full_name": "Ali"}


class FakeStores:
    def __init__(self, stores: list[Store], hosts: dict[str, str]) -> None:
        self.stores = {store.slug: store for store in stores}
        self.hosts = hosts
        self.calls = 0

    async def by_host(self, host: str) -> Store | None:
        self.calls += 1
        slug = self.hosts.get(host)
        return self.stores[slug] if slug else None

    async def get_by_slug(self, slug: str) -> Store | None:
        return self.stores.get(slug)


def fake_stores() -> FakeStores:
    stores = [
        Store("id-main", "Main", "main"),
        Store("id-ali", "Ali", "ali"),
        Store("id-sam", "Sam", "sam", active=False),
    ]
    return FakeStores(stores, {"ali.example": "ali", "sam.example": "sam"})


RESOLVER_CASES = [
    ("ali.example", "shops.test", "main", "id-ali"),
    ("ALI.Example.:8443", "shops.test", "main", "id-ali"),
    ("ali.shops.test", "shops.test", "", "id-ali"),
    ("Ali.Shops.Test:443", "shops.test", "", "id-ali"),
    ("anything.else", "shops.test", "main", "id-main"),
    ("deep.ali.shops.test", "shops.test", "main", None),
    ("deep.ali.shops.test", "shops.test", "", None),
    ("nobody.shops.test", "shops.test", "", None),
    ("shops.test", "shops.test", "main", "id-main"),
    ("shops.test", "shops.test", "", None),
    ("www.shops.test", "shops.test", "main", "id-main"),
    ("WWW.Shops.Test:443", "shops.test", "main", "id-main"),
    ("www.shops.test", "shops.test", "", None),
    ("notshops.test", "shops.test", "main", "id-main"),
    ("nobody.shops.test", "", "main", "id-main"),
    ("anything.else", "shops.test", "", None),
    ("nobody.shops.test", "shops.test", "main", None),
    ("sam.example", "shops.test", "main", None),
    ("sam.shops.test", "shops.test", "main", None),
    ("", "", "main", "id-main"),
]


@pytest.mark.parametrize(("host", "base", "fallback", "expected"), RESOLVER_CASES)
async def test_resolver_rules_domain_then_base_label_then_fallback(host, base, fallback, expected):
    resolver = TenantResolver(fake_stores(), base, fallback)
    if expected is None:
        with pytest.raises(UnknownHost) as raised:
            await resolver.store_id(host)
        assert raised.value.code == "tenant.unknown_host"
        assert raised.value.status == 404
    else:
        assert await resolver.store_id(host) == expected


async def test_www_of_the_base_domain_serves_the_shop_that_owns_the_apex_domain():
    stores = fake_stores()
    stores.hosts["shops.test"] = "ali"
    resolver = TenantResolver(stores, "shops.test", "main")
    assert await resolver.store_id("shops.test") == "id-ali"
    assert await resolver.store_id("www.shops.test") == "id-ali"


async def test_a_custom_domain_under_the_base_domain_wins_over_the_slug_rule():
    stores = fake_stores()
    stores.hosts["deep.ali.shops.test"] = "ali"
    resolver = TenantResolver(stores, "shops.test", "main")
    assert await resolver.store_id("deep.ali.shops.test") == "id-ali"


PLATFORM_HOST_CASES = [
    ("admin.shops.test", "admin.shops.test"),
    ("Admin.Shops.Test:443", "admin.shops.test"),
    ("ali.shops.test", "ali.shops.test"),
    ("ali.example", "ali.example"),
    ("platform.else", "platform.else"),
]


@pytest.mark.parametrize(("host", "platform_host"), PLATFORM_HOST_CASES)
async def test_the_platform_host_is_never_a_shop(host, platform_host):
    resolver = TenantResolver(fake_stores(), "shops.test", "main", platform_host=platform_host)
    with pytest.raises(UnknownHost):
        await resolver.store_id(host)
    assert await resolver.store_id("anything.else") == "id-main"


def test_host_is_normalised_lowercase_without_port_or_trailing_dot():
    assert normalise_host("Shop.Example.COM.:8080") == "shop.example.com"
    assert normalise_host(None) == ""


async def test_resolver_cache_answers_repeat_hosts_until_ttl_or_clear():
    now = [0.0]
    stores = fake_stores()
    cache = TenantCache(ttl=30, monotonic=lambda: now[0])
    resolver = TenantResolver(stores, "", "main", cache)
    assert await resolver.store_id("ali.example") == "id-ali"
    assert await resolver.store_id("ali.example") == "id-ali"
    assert stores.calls == 1
    now[0] = 31.0
    await resolver.store_id("ali.example")
    assert stores.calls == 2
    cache.clear()
    await resolver.store_id("ali.example")
    assert stores.calls == 3


@pytest.fixture
async def goods(application, db_session, store_id, store_b):
    made = {}
    for key, store, name in (("a", store_id, "Olma"), ("b", store_b, "Nok")):
        category = await add_category(db_session, store, f"Meva-{key}")
        product = await add_product(db_session, store, name, category)
        await receive(application, db_session, store, product, "5")
        made[key] = {"category": category, "product": product}
    return made


def names(body: dict) -> list[str]:
    return sorted(tile["name_uz"] for tile in body["categories"])


async def test_each_host_sees_only_its_own_catalog(client, client_b, goods):
    assert names((await client.get("/api/catalog/home")).json()) == ["Meva-a"]
    assert names((await client_b.get("/api/catalog/home")).json()) == ["Meva-b"]
    own = await client_b.get(f"/api/catalog/products/{goods['b']['product']}")
    assert own.status_code == 200, own.text
    foreign = await client_b.get(f"/api/catalog/products/{goods['a']['product']}")
    assert foreign.status_code == 404
    assert (await client.get(f"/api/catalog/products/{goods['b']['product']}")).status_code == 404


async def test_each_host_sees_only_its_own_flags(application, db_session, client, client_b):
    flags = application.state.flags_service(db_session)
    key = next(iter((await client.get("/api/flags")).json()["flags"]))
    before = (await client.get("/api/flags")).json()["flags"][key]
    store_b_id = await SqlStoreRepo(db_session).by_host(HOST_B)
    await flags.set(key, not before, store_b_id.id)
    assert (await client.get("/api/flags")).json()["flags"][key] is before
    assert (await client_b.get("/api/flags")).json()["flags"][key] is (not before)


async def test_unknown_host_is_404_when_store_is_inactive(db_session, client_b, store_b):
    await db_session.execute(update(StoreRow).where(StoreRow.id == store_b).values(active=False))
    response = await client_b.get("/api/catalog/home")
    assert response.status_code == 404
    assert response.json()["code"] == "tenant.unknown_host"
    assert (await client_b.get("/api/health")).status_code == 200


async def test_customer_registered_on_b_exists_only_in_b(client, client_b, store_id, store_b):
    created = await client_b.post("/api/auth/customer/register", json=CUSTOMER)
    assert created.status_code == 201, created.text
    assert created.json()["store_id"] == store_b
    login_on_a = await client.post(
        "/api/auth/customer/login", json={"phone": PHONE, "password": CUSTOMER["password"]}
    )
    assert login_on_a.status_code == 401
    again_on_a = await client.post("/api/auth/customer/register", json=CUSTOMER)
    assert again_on_a.status_code == 201, again_on_a.text
    assert again_on_a.json()["store_id"] == store_id
    client_b.cookies.clear()
    assert (await client_b.post("/api/auth/customer/register", json=CUSTOMER)).status_code == 409


async def test_staff_of_b_cannot_log_in_on_host_a(client, client_b, store_b):
    assert (await login(client, "sam")).status_code == 401
    assert (await login(client_b, "sam")).status_code == 200
    assert (await login(client_b, "zara")).status_code == 401


async def test_session_of_a_is_unauthenticated_on_b_and_refresh_is_refused(
    client, client_b, store_b
):
    assert (await login(client)).status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 200
    for name, value in client.cookies.items():
        client_b.cookies.set(name, value)
    me = await client_b.get("/api/auth/me")
    assert me.status_code == 401
    assert (await client_b.get("/api/_probe/staff")).status_code == 401
    assert (await client_b.get("/api/catalog/home")).status_code == 200
    refused = await client_b.post("/api/auth/refresh")
    assert refused.status_code == 401
    assert (await client.post("/api/auth/refresh")).status_code == 200


async def test_guest_cart_cookie_of_a_shows_no_cart_on_b(client, client_b, goods):
    put = await client.put(f"/api/cart/items/{goods['a']['product']}", json={"qty": "0.5"})
    assert put.status_code == 200, put.text
    assert len((await client.get("/api/cart")).json()["lines"]) == 1
    for name, value in client.cookies.items():
        client_b.cookies.set(name, value)
    assert (await client_b.get("/api/cart")).json()["lines"] == []


async def test_photo_of_a_is_404_on_host_b(
    application, db_session, client, client_b, store_id, goods
):
    photo_id = await add_photo(db_session, store_id, goods["a"]["product"])
    await application.state.file_storage.put(f"{photo_id}-thumb", b"img", "image/webp")
    assert (await client.get(f"/api/files/products/{photo_id}/thumb")).status_code == 200
    assert (await client_b.get(f"/api/files/products/{photo_id}/thumb")).status_code == 404
