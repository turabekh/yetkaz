from typing import Protocol

from app.core.flags.entities import FlagValue


class FlagRepo(Protocol):
    async def all(self, store_id: str) -> dict[str, FlagValue]: ...

    async def upsert(self, value: FlagValue) -> None: ...

    async def delete(self, store_id: str, key: str) -> None: ...
