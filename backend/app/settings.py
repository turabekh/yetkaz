import ipaddress
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_ENVS = frozenset({"dev", "test"})
PLACEHOLDER_SECRET_KEY = "change-me-to-a-long-random-string"
MIN_SECRET_KEY_BYTES = 32
PLACEHOLDER_OWNER_PASSWORD = "change-me-12-chars"


def usable_secret_key(key: str) -> bool:
    return key != PLACEHOLDER_SECRET_KEY and len(key.encode()) >= MIN_SECRET_KEY_BYTES


def trusted_proxies(raw: str) -> list[str]:
    entries = [entry.strip() for entry in raw.split(",") if entry.strip()]
    for entry in entries:
        try:
            ipaddress.ip_network(entry, strict=False)
        except ValueError as exc:
            raise RuntimeError(
                f"TRUSTED_PROXY_IPS entry {entry!r} is not an IP address or CIDR network"
            ) from exc
    return entries


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    app_env: str = "dev"
    database_url: str = "postgresql+asyncpg://yetkaz:yetkaz@db:5432/yetkaz"
    test_database_url: str = "postgresql+asyncpg://yetkaz:yetkaz@db:5432/yetkaz_test"
    secret_key: str = ""
    owner_username: str = "owner"
    owner_password: str = ""
    demo_staff_password: str = ""
    seed_on_startup: bool = True
    repo_dir: str = "/repo"
    file_storage: Literal["local", "memory"] = "local"
    files_dir: str = "/data"
    telegram_webhook_url: str = ""
    telegram_webhook_port: int = 8043
    trusted_proxy_ips: str = ""
    platform_base_domain: str = ""
    tenant_fallback_slug: str = "main"
    platform_host: str = ""
    platform_admin_username: str = ""
    platform_admin_password: str = ""
    site_address: str = ""

    @property
    def secure_cookies(self) -> bool:
        return self.app_env not in INSECURE_ENVS


@lru_cache
def get_settings() -> AppSettings:
    return AppSettings()
