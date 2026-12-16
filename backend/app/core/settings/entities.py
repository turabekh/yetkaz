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
    "brand",
    "orders",
    "delivery",
    "picking",
    "inventory",
    "voice",
    "telegram",
    "notifications",
    "payments",
    "auth",
    "system",
)


PLATFORM = "platform"
SHOP = "shop"
TELEGRAM_TOKEN = "telegram_token"
TELEGRAM_TOKEN_SHAPE = re.compile(r"\d{5,12}:[A-Za-z0-9_-]{30,}")
SOURCE_SHOP = "shop"
SOURCE_ENVIRONMENT = "environment"
SOURCE_NONE = "none"
HINT_MIN_LENGTH = 12
ENCRYPTED_PREFIX = "enc:v1:"


def secret_hint(value: str) -> str | None:
    return f"\u2026{value[-4:]}" if len(value) >= HINT_MIN_LENGTH else None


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
    fields: frozenset[str] | None = None
    scope: str = "platform"

    @property
    def env_only(self) -> bool:
        return self.secret or self.env_var is not None

    @property
    def shop_scoped(self) -> bool:
        return self.env_only and self.scope == SHOP

    @property
    def platform_only(self) -> bool:
        return self.env_only and self.scope != SHOP

    @property
    def visible_scope(self) -> str:
        return PLATFORM if self.platform_only else SHOP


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
    source: str = SOURCE_NONE
    hint: str | None = None


BRAND_COLOR = "brand_color"
HTTPS_URL = "https_url"
HTTPS_URL_SHAPE = re.compile(r"https://[^\s/?#]+\.[^\s/?#]+(?:[/?#]\S*)?")


def is_https_url(value: str) -> bool:
    return bool(HTTPS_URL_SHAPE.fullmatch(value))


HOST_LIST = "host_list"
HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def is_host_list(value: str) -> bool:
    hosts = value.split(",")
    return bool(value) and all(
        0 < len(h) <= 253
        and "." in h
        and all(HOST_LABEL.fullmatch(label) for label in h.split("."))
        for h in hosts
    )


YANDEX_API_URL = "yandex_api_url"
YANDEX_API_HOSTS = frozenset({"b2b.taxi.yandex.net", "b2b.taxi.tst.yandex.net"})
EMAIL = "email"
EMAIL_SHAPE = re.compile(
    r"[^\s@<>,;]+@[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?\.[a-z]{2,63}", re.IGNORECASE
)


def is_yandex_api_url(value: str) -> bool:
    return value.rstrip("/") in {f"https://{host}" for host in YANDEX_API_HOSTS}


def is_email(value: str) -> bool:
    return len(value) <= 254 and bool(EMAIL_SHAPE.fullmatch(value))


TILE_URL = "tile_url"
PLAIN_TEXT = "plain_text"
TILE_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
TILE_REQUIRED = frozenset({"z", "x", "y"})
TILE_ALLOWED = frozenset({"s", "z", "x", "y", "r"})


def is_tile_url(value: str) -> bool:
    if not is_https_url(value) or value.count("{") != value.count("}"):
        return False
    names = TILE_PLACEHOLDER.findall(value)
    stripped = TILE_PLACEHOLDER.sub("", value)
    if "{" in stripped or "}" in stripped:
        return False
    return set(names) >= TILE_REQUIRED and set(names) <= TILE_ALLOWED


def is_plain_text(value: str) -> bool:
    return "<" not in value and ">" not in value and value.isprintable()


ORDER_TEMPLATE = "order_template"
TEMPLATE_FIELDS = frozenset({"number", "total", "status", "reason", "shop"})
TEMPLATE_PLACEHOLDER = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")
TEMPLATE_MAX_LENGTH = 3000


def template_fields(value: str) -> list[str] | None:
    names: list[str] = []
    position = 0
    for match in TEMPLATE_PLACEHOLDER.finditer(value):
        gap = value[position : match.start()]
        if "{" in gap or "}" in gap:
            return None
        if match.group(1) is not None:
            names.append(match.group(1))
        position = match.end()
    tail = value[position:]
    if "{" in tail or "}" in tail:
        return None
    return names


SUBSTITUTE_TEMPLATE = "substitute_template"
SUBSTITUTE_FIELDS = frozenset({"product", "substitute", "qty", "price", "minutes"})
OUTCOME_TEMPLATE = "outcome_template"
OUTCOME_FIELDS = frozenset({"product"})
COURIER_TEMPLATE = "courier_template"
COURIER_FIELDS = frozenset({"number", "name", "phone", "address", "bags", "amount"})
PROPOSAL_TEMPLATE = "proposal_template"
PROPOSAL_FIELDS = frozenset({"qty", "name", "total", "phrase", "fee", "count", "number"})


def is_order_template(value: str, fields: frozenset[str] = TEMPLATE_FIELDS) -> bool:
    names = template_fields(value)
    return (
        len(value) <= TEMPLATE_MAX_LENGTH
        and names is not None
        and set(names) <= fields
        and "<" not in value
        and ">" not in value
        and value.replace("\n", "").isprintable()
        and bool(value.strip())
    )
