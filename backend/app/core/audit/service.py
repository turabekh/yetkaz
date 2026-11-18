import base64
import binascii
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from enum import Enum
from typing import Any

from app.core.audit.entities import (
    AuditContext,
    AuditCursor,
    AuditEntry,
    AuditFacets,
    AuditFilters,
    AuditPage,
)
from app.core.audit.errors import InvalidCursor, InvalidDateRange
from app.core.audit.ports import AuditRepo
from app.core.audit.snapshot import snapshot
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.timezone import STORE_TIME_ZONE

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200


class Unset(Enum):
    TOKEN = "unset"


FROM_CONTEXT = Unset.TOKEN


def encode_cursor(cursor: AuditCursor) -> str:
    raw = json.dumps([cursor.created_at.isoformat(), cursor.id]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(value: str) -> AuditCursor:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        created_at, entry_id = json.loads(raw)
        parsed = datetime.fromisoformat(created_at)
        uuid.UUID(entry_id)
    except (binascii.Error, ValueError, TypeError, AttributeError, UnicodeDecodeError) as exc:
        raise InvalidCursor() from exc
    if parsed.tzinfo is None or not isinstance(entry_id, str) or not entry_id:
        raise InvalidCursor()
    return AuditCursor(created_at=parsed, id=entry_id)


def store_day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, STORE_TIME_ZONE).astimezone(UTC)


def day_range(filters: AuditFilters) -> tuple[datetime | None, datetime | None]:
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise InvalidDateRange()
    start = store_day_start(filters.date_from) if filters.date_from else None
    end = store_day_start(filters.date_to + timedelta(days=1)) if filters.date_to else None
    return start, end


@dataclass
class AuditService:
    repo: AuditRepo
    clock: Clock
    context: AuditContext = field(default_factory=AuditContext)

    async def record(
        self,
        action: str,
        entity: str,
        entity_id: str | None,
        before: Any = None,
        after: Any = None,
        *,
        store_id: str | None = None,
        actor_id: str | Unset | None = FROM_CONTEXT,
    ) -> AuditEntry:
        store = store_id or self.context.store_id
        if store is None:
            raise ValueError("audit.record needs a store_id")
        entry = AuditEntry(
            id=new_id(),
            store_id=store,
            actor_id=self.context.actor_id if isinstance(actor_id, Unset) else actor_id,
            impersonator_id=self.context.impersonator_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            before=snapshot(before),
            after=snapshot(after),
            ip=self.context.ip,
            created_at=self.clock.now(),
        )
        await self.repo.add(entry)
        return entry

    async def entries(
        self,
        store_id: str,
        filters: AuditFilters,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
    ) -> AuditPage:
        start, end = day_range(filters)
        after = decode_cursor(cursor) if cursor else None
        size = max(1, min(limit, MAX_PAGE_SIZE))
        rows = await self.repo.find(
            store_id,
            filters.actor_id,
            filters.action,
            filters.entity,
            start,
            end,
            (after.created_at, after.id) if after else None,
            size + 1,
        )
        items = rows[:size]
        next_cursor = None
        if len(rows) > size:
            last = items[-1]
            next_cursor = encode_cursor(AuditCursor(last.created_at, last.id))
        return AuditPage(items=items, next_cursor=next_cursor)

    async def facets(self, store_id: str) -> AuditFacets:
        return AuditFacets(
            actions=await self.repo.actions(store_id),
            entities=await self.repo.entities(store_id),
            actors=await self.repo.actors(store_id),
        )
