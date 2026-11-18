from datetime import datetime
from typing import Protocol

from app.core.audit.entities import AuditActor, AuditEntry


class AuditRepo(Protocol):
    async def add(self, entry: AuditEntry) -> None: ...

    async def find(
        self,
        store_id: str,
        actor_id: str | None,
        action: str | None,
        entity: str | None,
        start: datetime | None,
        end: datetime | None,
        after: tuple[datetime, str] | None,
        limit: int,
    ) -> list[AuditEntry]: ...

    async def actions(self, store_id: str) -> list[str]: ...

    async def entities(self, store_id: str) -> list[str]: ...

    async def actors(self, store_id: str) -> list[AuditActor]: ...
