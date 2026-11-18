from typing import Protocol

from app.core.dev.entities import DatabaseHealth
from app.core.jobs.entities import WorkerHeartbeat


class KitFiles(Protocol):
    def read(self, relative: str) -> str | None: ...

    def listing(self, relative_dir: str, pattern: str) -> list[tuple[str, str]]: ...


class HealthProbe(Protocol):
    async def database(self) -> DatabaseHealth: ...

    async def queue_depth(self) -> int | None: ...

    async def worker(self) -> WorkerHeartbeat | None: ...
