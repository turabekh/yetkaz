import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any


class SettingType(StrEnum):
    INT = "int"
    DECIMAL = "decimal"
    BOOL = "bool"
    STR = "str"
    ENUM = "enum"
    TEXT = "text"
    JSON = "json"


GROUPS = (
    "store",
    "orders",
    "delivery",
    "picking",
    "inventory",
    "voice",
    "telegram",
    "payments",
    "auth",
    "system",
)


@dataclass(frozen=True)
class SettingDef:
    key: str
    type: SettingType
    group: str
    label: str
    description: str
    default: Any = None
    min: int | Decimal | None = None
    max: int | Decimal | None = None
    options: tuple[str, ...] = ()
    secret: bool = False
    env_var: str | None = None
    format: str | None = None

    @property
    def env_only(self) -> bool:
        return self.secret or self.env_var is not None


@dataclass(frozen=True)
class ConfigValue:
    store_id: str
    key: str
    value: Any
    updated_by: str | None
    updated_at: datetime
    updated_by_username: str | None = None


@dataclass(frozen=True)
class SettingView:
    definition: SettingDef
    value: Any
    is_set: bool
    overridden: bool
    updated_by: str | None = None
    updated_by_username: str | None = None
    updated_at: datetime | None = None


HTTPS_URL = "https_url"
HTTPS_URL_SHAPE = re.compile(r"https://[^\s/?#]+\.[^\s/?#]+(?:[/?#]\S*)?")


def is_https_url(value: str) -> bool:
    return bool(HTTPS_URL_SHAPE.fullmatch(value))
