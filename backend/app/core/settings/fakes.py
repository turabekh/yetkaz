from dataclasses import replace
from typing import Any

from app.core.settings.entities import ConfigValue


class InMemoryConfigRepo:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], ConfigValue] = {}
        self.usernames: dict[str, str] = {}

    async def all(self, store_id: str) -> dict[str, ConfigValue]:
        return {
            key: replace(row, updated_by_username=self.usernames.get(row.updated_by or ""))
            for (store, key), row in self.rows.items()
            if store == store_id
        }

    async def upsert(self, value: ConfigValue) -> None:
        self.rows[(value.store_id, value.key)] = value

    async def delete(self, store_id: str, key: str) -> None:
        self.rows.pop((store_id, key), None)


class FakeEnvironment:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = dict(values or {})

    def read(self, name: str) -> Any:
        return self.values.get(name) or None


class FakeCipher:
    def encrypt(self, plain: str) -> str:
        return plain[::-1]

    def decrypt(self, token: str) -> str:
        return token[::-1]
