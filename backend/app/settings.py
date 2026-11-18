from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_ENVS = frozenset({"dev", "test"})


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

    @property
    def secure_cookies(self) -> bool:
        return self.app_env not in INSECURE_ENVS


@lru_cache
def get_settings() -> AppSettings:
    return AppSettings()
