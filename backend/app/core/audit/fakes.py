from datetime import datetime

from app.core.audit.entities import AuditActor, AuditEntry


class InMemoryAuditRepo:
    def __init__(self) -> None:
        self.rows: list[AuditEntry] = []

    async def add(self, entry: AuditEntry) -> None:
        self.rows.append(entry)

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
    ) -> list[AuditEntry]:
        rows = [
            r
            for r in self.rows
            if r.store_id == store_id
            and (actor_id is None or r.actor_id == actor_id)
            and (action is None or r.action == action)
            and (entity is None or r.entity == entity)
            and (start is None or r.created_at >= start)
            and (end is None or r.created_at < end)
            and (after is None or (r.created_at, r.id) < after)
        ]
        rows.sort(key=lambda r: (r.created_at, r.id), reverse=True)
        return rows[:limit]

    async def actions(self, store_id: str) -> list[str]:
        return sorted({r.action for r in self.rows if r.store_id == store_id})

    async def entities(self, store_id: str) -> list[str]:
        return sorted({r.entity for r in self.rows if r.store_id == store_id})

    async def actors(self, store_id: str) -> list[AuditActor]:
        seen = {r.actor_id: r.actor_username for r in self.rows if r.store_id == store_id}
        return sorted(
            (AuditActor(i, name or "") for i, name in seen.items() if i), key=lambda a: a.username
        )
