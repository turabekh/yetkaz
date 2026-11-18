from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditEntryOut(BaseModel):
    id: str
    created_at: datetime
    actor_id: str | None
    actor_username: str | None
    impersonator_id: str | None
    impersonator_username: str | None
    action: str
    entity: str
    entity_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    ip: str | None


class AuditPageOut(BaseModel):
    items: list[AuditEntryOut]
    next_cursor: str | None


class AuditActorOut(BaseModel):
    id: str
    username: str


class AuditFacetsOut(BaseModel):
    actions: list[str]
    entities: list[str]
    actors: list[AuditActorOut]


class SettingOut(BaseModel):
    key: str
    group: str
    type: str
    label: str
    description: str
    default: Any
    value: Any
    min: int | str | None
    max: int | str | None
    options: list[str]
    secret: bool
    env_var: str | None
    read_only: bool
    is_set: bool
    overridden: bool
    updated_by: str | None
    updated_by_username: str | None
    updated_at: datetime | None


class SettingsListOut(BaseModel):
    items: list[SettingOut]


class SettingIn(BaseModel):
    value: Any


class FlagOut(BaseModel):
    key: str
    label: str
    description: str
    default: bool
    enabled: bool
    overridden: bool
    updated_by: str | None
    updated_by_username: str | None
    updated_at: datetime | None


class FlagsListOut(BaseModel):
    items: list[FlagOut]


class FlagIn(BaseModel):
    model_config = ConfigDict(strict=True)

    enabled: bool


class PublicFlagsOut(BaseModel):
    flags: dict[str, bool]
