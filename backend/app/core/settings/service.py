import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.audit.service import AuditService
from app.core.branding.colors import primary_color_problem
from app.core.clock import Clock
from app.core.settings.entities import (
    BRAND_COLOR,
    COURIER_FIELDS,
    COURIER_TEMPLATE,
    EMAIL,
    HOST_LIST,
    HTTPS_URL,
    ORDER_TEMPLATE,
    OUTCOME_FIELDS,
    OUTCOME_TEMPLATE,
    PLAIN_TEXT,
    PROPOSAL_FIELDS,
    PROPOSAL_TEMPLATE,
    SUBSTITUTE_FIELDS,
    SUBSTITUTE_TEMPLATE,
    TEMPLATE_MAX_LENGTH,
    TILE_URL,
    YANDEX_API_URL,
    ConfigValue,
    SettingDef,
    SettingType,
    SettingView,
    is_email,
    is_host_list,
    is_https_url,
    is_order_template,
    is_plain_text,
    is_tile_url,
    is_yandex_api_url,
)
from app.core.settings.errors import (
    EnvOnly,
    InvalidType,
    NotAnOption,
    OutOfRange,
    SecretReadOnly,
    UnknownSetting,
)
from app.core.settings.ports import ConfigRepo, EnvironmentSource
from app.core.settings.registry import REGISTRY

MAX_STR_LENGTH = 500
MAX_TEXT_LENGTH = 10000
MAX_SAFE_INT = 2**53 - 1
MAX_DECIMAL_LENGTH = 40
MAX_JSON_BYTES = 64 * 1024
PLAIN_DECIMAL = re.compile(r"-?\d+(\.\d+)?")
TEXT_TYPES = (SettingType.STR, SettingType.TEXT, SettingType.ENUM)


def coerce_number(definition: SettingDef, raw: Any) -> Any:
    if isinstance(raw, bool):
        raise InvalidType(definition.key)
    if definition.type is SettingType.INT:
        if not isinstance(raw, int):
            raise InvalidType(definition.key)
        if not -MAX_SAFE_INT <= raw <= MAX_SAFE_INT:
            raise OutOfRange(definition.key)
        return raw
    if not isinstance(raw, (int, str, Decimal)):
        raise InvalidType(definition.key)
    text = raw.strip() if isinstance(raw, str) else str(raw)
    if len(text) > MAX_DECIMAL_LENGTH:
        raise OutOfRange(definition.key)
    if not PLAIN_DECIMAL.fullmatch(text):
        raise InvalidType(definition.key)
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise InvalidType(definition.key) from exc


def coerce_json(definition: SettingDef, raw: Any) -> Any:
    try:
        serialised = json.dumps(raw, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise InvalidType(definition.key) from exc
    if len(serialised.encode()) > MAX_JSON_BYTES:
        raise OutOfRange(definition.key)
    return raw


def coerce_text(definition: SettingDef, raw: Any) -> str:
    if not isinstance(raw, str):
        raise InvalidType(definition.key)
    limit = MAX_TEXT_LENGTH if definition.type is SettingType.TEXT else MAX_STR_LENGTH
    if len(raw) > limit:
        raise OutOfRange(definition.key)
    value = raw.strip() if definition.type is SettingType.STR else raw
    if definition.type is SettingType.ENUM and value not in definition.options:
        raise NotAnOption(definition.key)
    too_long = definition.max is not None and len(value) > definition.max
    if definition.type is SettingType.STR and too_long:
        raise OutOfRange(definition.key)
    if definition.format == BRAND_COLOR:
        if primary_color_problem(value) is not None:
            raise InvalidType(definition.key)
        value = value.upper()
    if definition.format == HTTPS_URL and value and not is_https_url(value):
        raise InvalidType(definition.key)
    if definition.format == HOST_LIST and not is_host_list(value):
        raise InvalidType(definition.key)
    if definition.format == YANDEX_API_URL and not is_yandex_api_url(value):
        raise InvalidType(definition.key)
    if definition.format == EMAIL and value and not is_email(value):
        raise InvalidType(definition.key)
    if definition.format == TILE_URL and not is_tile_url(value):
        raise InvalidType(definition.key)
    if definition.format == PLAIN_TEXT and not is_plain_text(value):
        raise InvalidType(definition.key)
    if definition.format == ORDER_TEMPLATE and len(value) > TEMPLATE_MAX_LENGTH:
        raise OutOfRange(definition.key)
    if definition.format == ORDER_TEMPLATE and not is_order_template(value):
        raise InvalidType(definition.key)
    if definition.format == SUBSTITUTE_TEMPLATE and len(value) > TEMPLATE_MAX_LENGTH:
        raise OutOfRange(definition.key)
    if definition.format == SUBSTITUTE_TEMPLATE and not is_order_template(value, SUBSTITUTE_FIELDS):
        raise InvalidType(definition.key)
    if definition.format == OUTCOME_TEMPLATE and len(value) > TEMPLATE_MAX_LENGTH:
        raise OutOfRange(definition.key)
    if definition.format == OUTCOME_TEMPLATE and not is_order_template(value, OUTCOME_FIELDS):
        raise InvalidType(definition.key)
    if definition.format == COURIER_TEMPLATE and len(value) > TEMPLATE_MAX_LENGTH:
        raise OutOfRange(definition.key)
    if definition.format == COURIER_TEMPLATE and not is_order_template(value, COURIER_FIELDS):
        raise InvalidType(definition.key)
    if definition.format == PROPOSAL_TEMPLATE and not is_order_template(
        value, definition.fields if definition.fields is not None else PROPOSAL_FIELDS
    ):
        raise InvalidType(definition.key)
    return value


def coerce(definition: SettingDef, raw: Any) -> Any:
    kind = definition.type
    if kind in (SettingType.INT, SettingType.DECIMAL):
        value = coerce_number(definition, raw)
        if definition.min is not None and value < definition.min:
            raise OutOfRange(definition.key)
        if definition.max is not None and value > definition.max:
            raise OutOfRange(definition.key)
        return value
    if kind is SettingType.BOOL:
        if not isinstance(raw, bool):
            raise InvalidType(definition.key)
        return raw
    if kind in TEXT_TYPES:
        return coerce_text(definition, raw)
    return coerce_json(definition, raw)


def to_stored(definition: SettingDef, value: Any) -> Any:
    return str(value) if definition.type is SettingType.DECIMAL else value


def from_stored(definition: SettingDef, stored: Any) -> Any:
    return Decimal(stored) if definition.type is SettingType.DECIMAL else stored


@dataclass
class SettingsService:
    repo: ConfigRepo
    environment: EnvironmentSource
    clock: Clock
    audit: AuditService
    registry: dict[str, SettingDef] = field(default_factory=lambda: REGISTRY)
    cache: dict[str, dict[str, ConfigValue]] = field(default_factory=dict)

    def definition(self, key: str) -> SettingDef:
        definition = self.registry.get(key)
        if definition is None:
            raise UnknownSetting(key)
        return definition

    def store(self, store_id: str | None) -> str:
        store = store_id or self.audit.context.store_id
        if store is None:
            raise ValueError("settings need a store_id")
        return store

    async def overrides(self, store_id: str) -> dict[str, ConfigValue]:
        if store_id not in self.cache:
            self.cache[store_id] = await self.repo.all(store_id)
        return self.cache[store_id]

    # AI-CONTEXT: keys must be string literals at call sites; a static scan checks them.
    async def get(self, key: str, store_id: str | None = None) -> Any:
        definition = self.definition(key)
        if definition.env_only:
            return self.environment.read(definition.env_var or "")
        override = (await self.overrides(self.store(store_id))).get(key)
        if override is None:
            return definition.default
        return from_stored(definition, override.value)

    def view(self, definition: SettingDef, override: ConfigValue | None) -> SettingView:
        if definition.env_only:
            env = self.environment.read(definition.env_var or "")
            return SettingView(
                definition, None if definition.secret else env, env is not None, False
            )
        if override is None:
            return SettingView(definition, definition.default, True, False)
        return SettingView(
            definition,
            from_stored(definition, override.value),
            True,
            True,
            override.updated_by,
            override.updated_by_username,
            override.updated_at,
        )

    async def list(self, store_id: str | None = None) -> list[SettingView]:
        overrides = await self.overrides(self.store(store_id))
        return [self.view(d, overrides.get(d.key)) for d in self.registry.values()]

    async def one(self, key: str, store_id: str | None = None) -> SettingView:
        definition = self.definition(key)
        overrides = await self.overrides(self.store(store_id))
        return self.view(definition, overrides.get(key))

    def editable(self, key: str) -> SettingDef:
        definition = self.definition(key)
        if definition.secret:
            raise SecretReadOnly(key)
        if definition.env_only:
            raise EnvOnly(key)
        return definition

    async def set(self, key: str, raw: Any, store_id: str | None = None) -> Any:
        definition = self.editable(key)
        value = coerce(definition, raw)
        store = self.store(store_id)
        before = await self.get(key, store)
        await self.repo.upsert(
            ConfigValue(
                store_id=store,
                key=key,
                value=to_stored(definition, value),
                updated_by=self.audit.context.actor_id,
                updated_at=self.clock.now(),
            )
        )
        self.cache.pop(store, None)
        await self.audit.record(
            "settings.update",
            "setting",
            key,
            {"key": key, "value": before},
            {"key": key, "value": value},
            store_id=store,
        )
        return value

    async def reset(self, key: str, store_id: str | None = None) -> Any:
        definition = self.editable(key)
        store = self.store(store_id)
        if key not in await self.overrides(store):
            return definition.default
        before = await self.get(key, store)
        await self.repo.delete(store, key)
        self.cache.pop(store, None)
        await self.audit.record(
            "settings.reset",
            "setting",
            key,
            {"key": key, "value": before},
            {"key": key, "value": definition.default},
            store_id=store,
        )
        return definition.default
