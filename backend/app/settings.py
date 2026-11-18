from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    app_env: str = "dev"
    database_url: str = "postgresql+asyncpg://yetkaz:yetkaz@db:5432/yetkaz"
    test_database_url: str = "postgresql+asyncpg://yetkaz:yetkaz@db:5432/yetkaz_test"


@lru_cache
def get_settings() -> AppSettings:
    return AppSettings()
