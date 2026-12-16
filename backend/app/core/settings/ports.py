from typing import Any, Protocol

from app.core.settings.entities import ConfigValue


class ConfigRepo(Protocol):
    async def all(self, store_id: str) -> dict[str, ConfigValue]: ...

    async def upsert(self, value: ConfigValue) -> None: ...

    async def delete(self, store_id: str, key: str) -> None: ...


class EnvironmentSource(Protocol):
    def read(self, name: str) -> Any: ...


class SecretCipher(Protocol):
    def encrypt(self, plain: str) -> str: ...

    def decrypt(self, token: str) -> str: ...
