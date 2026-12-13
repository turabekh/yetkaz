import httpx
import pytest
from fastapi import FastAPI, Request
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core.clock import FixedClock
from app.core.dev.service import DevService
from app.core.settings.fakes import FakeEnvironment
from app.infra.kit.files import RepoKitFiles
from app.main import create_app, install_trusted_proxies, resolve_secret_key
from app.settings import PLACEHOLDER_SECRET_KEY, AppSettings, trusted_proxies

PROXY = "172.30.0.10"
CUSTOMER = "203.0.113.7"
DSN = "postgresql+asyncpg://unused/none"


def probe_app(raw: str) -> FastAPI:
    application = FastAPI()

    @application.get("/ip")
    async def ip(request: Request) -> dict[str, str | None]:
        return {"ip": request.client.host if request.client else None}

    install_trusted_proxies(application, raw)
    return application


async def seen_ip(raw: str, peer: str, forwarded: str | None) -> str:
    transport = httpx.ASGITransport(app=probe_app(raw), client=(peer, 40000))
    headers = {} if forwarded is None else {"X-Forwarded-For": forwarded}
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/ip", headers=headers)
    return response.json()["ip"]


async def test_trusted_peer_forwarded_for_becomes_the_client_ip() -> None:
    assert await seen_ip(PROXY, PROXY, CUSTOMER) == CUSTOMER


async def test_trusted_network_in_cidr_form_is_accepted() -> None:
    assert await seen_ip("10.0.0.1, 172.30.0.0/24", PROXY, CUSTOMER) == CUSTOMER


async def test_untrusted_peer_forwarded_for_is_ignored() -> None:
    assert await seen_ip(PROXY, "198.51.100.9", CUSTOMER) == "198.51.100.9"


async def test_empty_setting_ignores_forwarded_for_even_from_the_proxy() -> None:
    assert await seen_ip("", PROXY, CUSTOMER) == PROXY


async def test_client_supplied_forwarded_for_prefix_cannot_spoof_the_ip() -> None:
    assert await seen_ip(PROXY, PROXY, f"1.2.3.4, {CUSTOMER}") == CUSTOMER


async def test_trusted_peer_without_the_header_keeps_the_peer_ip() -> None:
    assert await seen_ip(PROXY, PROXY, None) == PROXY


@pytest.mark.parametrize("raw", ["*", "proxy", "172.30.0.10,*", "10.0.0.0/33"])
def test_trusted_proxy_entries_must_be_ips_or_networks(raw) -> None:
    with pytest.raises(RuntimeError):
        trusted_proxies(raw)


def test_trusted_proxy_setting_is_split_and_trimmed() -> None:
    assert trusted_proxies(" 172.30.0.10 , ,10.0.0.0/8 ") == ["172.30.0.10", "10.0.0.0/8"]
    assert trusted_proxies("") == []


def test_trusted_proxy_setting_is_read_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", PROXY)
    assert AppSettings().trusted_proxy_ips == PROXY
    monkeypatch.delenv("TRUSTED_PROXY_IPS")
    assert AppSettings().trusted_proxy_ips == ""


def test_api_app_puts_the_proxy_middleware_outermost_when_configured() -> None:
    application = create_app(DSN, settings=AppSettings(app_env="test", trusted_proxy_ips=PROXY))
    assert application.user_middleware[0].cls is ProxyHeadersMiddleware


def test_api_app_has_no_proxy_middleware_by_default() -> None:
    application = create_app(DSN, settings=AppSettings(app_env="test", trusted_proxy_ips=""))
    assert all(item.cls is not ProxyHeadersMiddleware for item in application.user_middleware)


@pytest.mark.parametrize("key", ["", PLACEHOLDER_SECRET_KEY, "short-key"])
def test_prod_refuses_to_start_with_an_empty_or_example_secret_key(key) -> None:
    with pytest.raises(RuntimeError):
        create_app(DSN, settings=AppSettings(app_env="prod", secret_key=key))


def test_prod_starts_with_a_real_secret_key_and_secure_cookies() -> None:
    settings = AppSettings(app_env="prod", secret_key="k" * 40, repo_dir="/no/such/repo")
    assert resolve_secret_key(settings, None) == "k" * 40
    application = create_app(DSN, settings=settings)
    assert application.state.secure_cookies is True


def test_missing_repo_dir_reads_as_empty_instead_of_crashing() -> None:
    files = RepoKitFiles("/no/such/repo")
    assert files.read("docs/features.json") is None
    assert files.listing("docs/kit", "*.md") == []


def test_dev_service_is_built_over_a_missing_repo_dir() -> None:
    service = DevService(RepoKitFiles("/no/such/repo"), FixedClock(), FakeEnvironment())
    assert service is not None
