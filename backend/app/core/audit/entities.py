from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

Snapshot = dict[str, Any] | None


@dataclass(frozen=True)
class AuditContext:
    store_id: str | None = None
    actor_id: str | None = None
    impersonator_id: str | None = None
    ip: str | None = None


@dataclass(frozen=True)
class AuditEntry:
    id: str
    store_id: str
    actor_id: str | None
    impersonator_id: str | None
    action: str
    entity: str
    entity_id: str | None
    before: Snapshot
    after: Snapshot
    ip: str | None
    created_at: datetime
    actor_username: str | None = None
    impersonator_username: str | None = None


@dataclass(frozen=True)
class AuditFilters:
    actor_id: str | None = None
    action: str | None = None
    entity: str | None = None
    date_from: date | None = None
    date_to: date | None = None


@dataclass(frozen=True)
class AuditCursor:
    created_at: datetime
    id: str


@dataclass(frozen=True)
class AuditPage:
    items: list[AuditEntry]
    next_cursor: str | None


@dataclass(frozen=True)
class AuditActor:
    id: str
    username: str


@dataclass(frozen=True)
class AuditFacets:
    actions: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    actors: list[AuditActor] = field(default_factory=list)
