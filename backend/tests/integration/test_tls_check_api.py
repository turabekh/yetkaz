import pytest
from sqlalchemy import update

from app.core.accounts.entities import Store
from app.core.tenancy.certificates import CertificateHosts, certificate_host, site_host
from app.core.tenancy.resolver import TenantResolver
from app.infra.db.models import StoreRow
from app.infra.db.repos.accounts import SqlStoreRepo
from tests.integration.conftest import HOST_B

URL = "/api/internal/tls-check"
BASE = "shops.test"
PLATFORM = "admin.shops.test"
SITE = "old.example.test"


class FakeStores:
    def __init__(self) -> None:
        self.stores = {
            "main": Store("id-main", "Main", "main"),
            "ali": Store("id-ali", "Ali", "ali"),
            "sam": Store("id-sam", "Sam", "sam", active=False),
        }
        self.hosts = {"ali.example": "ali", "sam.example": "sam"}
        self.calls = 0

    async def by_host(self, host: str) -> Store | None:
        self.calls += 1
        slug = self.hosts.get(host)
        return self.stores[slug] if slug else None

    async def get_by_slug(self, slug: str) -> Store | None:
        self.calls += 1
        return self.stores.get(slug)


CERTIFICATE_CASES = [
    (SITE, True),
    ("OLD.Example.Test", True),
    (BASE, True),
    ("www." + BASE, True),
    (PLATFORM, True),
    ("ali." + BASE, True),
    ("main." + BASE, True),
    ("ali.example", True),
    ("sam." + BASE, False),
    ("sam.example", False),
    ("nobody." + BASE, False),
    ("deep.ali." + BASE, False),
    ("www.ali.example", False),
    ("anything.else", False),
    ("", False),
    (None, False),
    ("localhost", False),
    ("127.0.0.1", False),
    ("203.0.113.7", False),
    ("[::1]", False),
    ("::1", False),
    ("ali." + BASE + ":443", False),
    ("ali." + BASE + ".", False),
    ("*." + BASE, False),
    ("-ali." + BASE, False),
    ("ali_x." + BASE, False),
    ("ali..example", False),
    ("ali.example/path", False),
    ("ali example", False),
    ("a" * 64 + "." + BASE, False),
    ("a." * 130 + "test", False),
]


@pytest.mark.parametrize(("domain", "expected"), CERTIFICATE_CASES)
async def test_certificate_is_allowed_only_for_fixed_hosts_and_active_shops(domain, expected):
    hosts = CertificateHosts(FakeStores(), SITE, BASE, PLATFORM)
    assert await hosts.allowed(domain) is expected


async def test_without_a_base_domain_only_site_address_and_active_shop_domains_pass():
    hosts = CertificateHosts(FakeStores(), SITE, "", "")
    assert await hosts.allowed(SITE) is True
    assert await hosts.allowed("ali.example") is True
    assert await hosts.allowed("ali." + BASE) is False
    assert await hosts.allowed("www." + BASE) is False


async def test_nothing_configured_allows_no_fixed_host():
    hosts = CertificateHosts(FakeStores())
    assert hosts.fixed() == set()
    assert await hosts.allowed("anything.else") is False


async def test_malformed_names_and_fixed_hosts_are_answered_without_a_query():
    stores = FakeStores()
    hosts = CertificateHosts(stores, SITE, BASE, PLATFORM)
    for domain in ("127.0.0.1", "bad name", "", SITE, BASE, "www." + BASE, PLATFORM):
        await hosts.allowed(domain)
    assert stores.calls == 0


def test_site_address_may_carry_a_scheme_or_a_port():
    assert site_host("https://Old.Example.Test:8443") == SITE
    assert site_host(" old.example.test ") == SITE
    assert site_host("") == ""


def test_certificate_host_keeps_a_plain_name_and_refuses_addresses():
    assert certificate_host("Shop.Example.Test") == "shop.example.test"
    assert certificate_host("10.0.0.1") is None


@pytest.fixture
def certificate_settings(application, monkeypatch):
    def configure(site: str = SITE, base: str = BASE, platform: str = PLATFORM) -> None:
        monkeypatch.setattr(
            application.state,
            "certificate_hosts",
            lambda session: CertificateHosts(SqlStoreRepo(session), site, base, platform),
        )

    configure()
    return configure


async def check(client, domain: str) -> int:
    response = await client.get(URL, params={"domain": domain})
    assert response.content == b""
    return response.status_code


async def test_tls_check_is_200_for_fixed_hosts_without_any_session(client, certificate_settings):
    for domain in (SITE, BASE, "www." + BASE, PLATFORM):
        assert await check(client, domain) == 200


async def test_tls_check_is_200_for_an_active_shop_slug_and_its_custom_domain(
    client, certificate_settings, store_b
):
    assert await check(client, "shop-b." + BASE) == 200
    assert await check(client, HOST_B) == 200
    assert await check(client, "SHOP-B." + BASE) == 200


async def test_tls_check_is_404_for_an_inactive_shop(
    client, certificate_settings, db_session, store_b
):
    await db_session.execute(update(StoreRow).where(StoreRow.id == store_b).values(active=False))
    assert await check(client, "shop-b." + BASE) == 404
    assert await check(client, HOST_B) == 404


@pytest.mark.parametrize(
    "domain",
    ["nobody." + BASE, "a.shop-b." + BASE, "stranger.example", "203.0.113.7", "bad name", ""],
)
async def test_tls_check_is_404_for_everything_else(client, certificate_settings, store_b, domain):
    assert await check(client, domain) == 404


async def test_tls_check_without_the_domain_parameter_is_404(client, certificate_settings):
    response = await client.get(URL)
    assert response.status_code == 404
    assert response.content == b""


async def test_tls_check_refuses_an_oversized_domain_before_any_lookup(
    client, certificate_settings
):
    response = await client.get(URL, params={"domain": "a" * 1001})
    assert response.status_code == 422


async def test_tls_check_ignores_the_request_host(application, certificate_settings, store_b):
    from httpx import ASGITransport, AsyncClient

    transport = ASGITransport(app=application, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://py:8042") as http:
        assert await check(http, "shop-b." + BASE) == 200
        assert await check(http, "nobody." + BASE) == 404


async def test_flags_fail_soft_and_shop_endpoints_are_unknown_on_the_platform_host(
    application, monkeypatch, store_b
):
    from httpx import ASGITransport, AsyncClient

    cache = application.state.tenant_cache
    monkeypatch.setattr(
        application.state,
        "tenant_resolver",
        lambda session: TenantResolver(SqlStoreRepo(session), BASE, "main", cache, PLATFORM),
    )
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url=f"http://{PLATFORM}") as http:
        flags = await http.get("/api/flags")
        assert flags.status_code == 200
        assert isinstance(flags.json()["flags"], dict)
        brand = await http.get("/api/public/brand")
        assert brand.status_code == 404
        assert brand.json()["code"] == "tenant.unknown_host"
        assert (await http.get("/api/health")).status_code == 200
    async with AsyncClient(transport=transport, base_url=f"http://nobody.{BASE}") as http:
        assert (await http.get("/api/public/brand")).status_code == 404
        assert (await http.get("/api/flags")).status_code == 200
    async with AsyncClient(transport=transport, base_url=f"http://shop-b.{BASE}") as http:
        assert (await http.get("/api/public/brand")).status_code == 200
