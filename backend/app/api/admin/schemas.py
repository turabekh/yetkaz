from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.accounts.entities import Role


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
    scope: str
    source: str
    hint: str | None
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


class StaffOut(BaseModel):
    id: str
    username: str | None
    roles: list[Role]
    active: bool
    locale: str
    created_at: datetime | None
    updated_at: datetime | None


class StaffListOut(BaseModel):
    items: list[StaffOut]


class StaffCreateIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)
    roles: list[Role] = Field(max_length=len(Role))
    locale: Literal["uz", "ru"] = "uz"


class StaffRolesIn(BaseModel):
    roles: list[Role] = Field(max_length=len(Role))


class StaffPasswordIn(BaseModel):
    password: str = Field(max_length=256)
