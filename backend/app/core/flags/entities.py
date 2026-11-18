from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class FlagDef:
    key: str
    label: str
    description: str
    default: bool = False


@dataclass(frozen=True)
class FlagValue:
    store_id: str
    key: str
    enabled: bool
    updated_by: str | None
    updated_at: datetime
    updated_by_username: str | None = None


@dataclass(frozen=True)
class FlagView:
    definition: FlagDef
    enabled: bool
    overridden: bool
    updated_by: str | None = None
    updated_by_username: str | None = None
    updated_at: datetime | None = None
