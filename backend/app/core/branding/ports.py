from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class StoreBrand:
    store_id: str
    logo_key: str | None
    logo_version: int
    updated_at: datetime


class BrandRepo(Protocol):
    async def get(self, store_id: str) -> StoreBrand | None: ...

    async def save(self, brand: StoreBrand) -> None: ...


class LogoProcessor(Protocol):
    async def render(self, data: bytes, sizes: tuple[int, ...]) -> dict[int, bytes]: ...
