import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.errors import DomainError
from app.core.settings.entities import GROUPS, SettingDef, SettingType
from app.core.settings.fakes import FakeEnvironment, InMemoryConfigRepo
from app.core.settings.registry import REGISTRY
from app.core.settings.service import SettingsService, coerce

APP = Path(__file__).resolve().parents[2] / "app"
SETTINGS_READ = re.compile(r"\bsettings\.get\(\s*[\"']([^\"']+)[\"']")
STORE = "s1"
T = SettingType

TEST_REGISTRY = {
    d.key: d
    for d in (
        SettingDef("t.count", T.INT, "system", "Count", "A count.", default=3, min=0, max=10),
        SettingDef(
            "t.ratio",
            T.DECIMAL,
            "system",
            "Ratio",
            "A ratio.",
            default=Decimal("1.5"),
            min=Decimal("0"),
            max=Decimal("2"),
        ),
        SettingDef("t.big", T.INT, "system", "Big", "An unbounded count.", default=0),
        SettingDef("t.on", T.BOOL, "system", "On", "A switch.", default=False),
        SettingDef("t.name", T.STR, "system", "Name", "A name.", default="x"),
        SettingDef("t.mode", T.ENUM, "system", "Mode", "A mode.", default="a", options=("a", "b")),
        SettingDef("t.body", T.TEXT, "system", "Body", "A text.", default=""),
        SettingDef("t.extra", T.JSON, "system", "Extra", "A blob.", default={}),
        SettingDef(
            "t.token", T.STR, "system", "Token", "A secret.", secret=True, env_var="T_TOKEN"
        ),
        SettingDef("t.user", T.STR, "system", "User", "An env id.", env_var="T_USER"),
    )
}


def make_settings(registry=None, env=None):
    clock = FixedClock()
    audit_repo = InMemoryAuditRepo()
    audit = AuditService(audit_repo, clock, AuditContext(STORE, "u1", None, None))
    service = SettingsService(
        InMemoryConfigRepo(), FakeEnvironment(env), clock, audit, registry or REGISTRY
    )
    return service, audit_repo


def error_of(exc: pytest.ExceptionInfo) -> tuple[str, dict | None]:
    return exc.value.code, exc.value.fields


def deeply_nested(depth: int) -> list:
    value: list = []
    for _ in range(depth):
        value = [value]
    return value


VALID_CASES = [
    ("t.count", 7, 7),
    ("t.big", 2**53 - 1, 2**53 - 1),
    ("t.big", -(2**53 - 1), -(2**53 - 1)),
    ("t.ratio", "-0", Decimal("0")),
    ("t.ratio", Decimal("1.5"), Decimal("1.5")),
    ("t.count", 0, 0),
    ("t.ratio", "1.250", Decimal("1.250")),
    ("t.ratio", 2, Decimal("2")),
    ("t.on", True, True),
    ("t.name", "  Ali  ", "Ali"),
    ("t.mode", "b", "b"),
    ("t.body", "line\nline", "line\nline"),
    ("t.extra", {"a": [1, 2]}, {"a": [1, 2]}),
]

INVALID_CASES = [
    ("t.count", "7", "settings.invalid_type"),
    ("t.count", True, "settings.invalid_type"),
    ("t.count", 1.5, "settings.invalid_type"),
    ("t.count", -1, "settings.out_of_range"),
    ("t.count", 11, "settings.out_of_range"),
    ("t.ratio", "abc", "settings.invalid_type"),
    ("t.ratio", "NaN", "settings.invalid_type"),
    ("t.ratio", 0.5, "settings.invalid_type"),
    ("t.ratio", "2.001", "settings.out_of_range"),
    ("t.on", 1, "settings.invalid_type"),
    ("t.name", 5, "settings.invalid_type"),
    ("t.name", "x" * 501, "settings.out_of_range"),
    ("t.mode", "c", "settings.not_an_option"),
    ("t.big", 2**53, "settings.out_of_range"),
    ("t.big", 10**30, "settings.out_of_range"),
    ("t.big", -(2**53), "settings.out_of_range"),
    ("t.ratio", "1e5", "settings.invalid_type"),
    ("t.ratio", "1_000", "settings.invalid_type"),
    ("t.ratio", "Infinity", "settings.invalid_type"),
    ("t.ratio", Decimal("NaN"), "settings.invalid_type"),
    ("t.ratio", "1." + "0" * 40, "settings.out_of_range"),
    ("t.extra", float("nan"), "settings.invalid_type"),
    ("t.extra", {"a": float("inf")}, "settings.invalid_type"),
    ("t.extra", deeply_nested(100_000), "settings.invalid_type"),
    ("t.extra", "x" * (64 * 1024), "settings.out_of_range"),
    ("t.token", "abc", "settings.secret_read_only"),
    ("t.user", "abc", "settings.env_only"),
]


@pytest.mark.parametrize(("key", "raw", "expected"), VALID_CASES)
async def test_set_accepts_each_type_and_get_returns_the_typed_value(key, raw, expected):
    settings, _ = make_settings(TEST_REGISTRY)
    await settings.set(key, raw)
    assert await settings.get(key) == expected


@pytest.mark.parametrize(("key", "raw", "code"), INVALID_CASES)
async def test_invalid_values_raise_a_code_with_the_setting_key_as_field(key, raw, code):
    settings, _ = make_settings(TEST_REGISTRY)
    with pytest.raises(DomainError) as exc:
        await settings.set(key, raw)
    assert exc.value.code == code
    assert list(exc.value.fields) == [key]


async def test_reading_an_unregistered_key_raises_unknown_key():
    settings, _ = make_settings()
    with pytest.raises(DomainError) as exc:
        await settings.get("nope.missing", STORE)
    assert error_of(exc) == ("settings.unknown_key", {"nope.missing": "unknown_key"})


async def test_database_override_wins_and_reset_returns_the_default():
    settings, _ = make_settings()
    assert await settings.get("order.min_total") == 0
    await settings.set("order.min_total", 50000)
    assert await settings.get("order.min_total") == 50000
    assert await settings.reset("order.min_total") == 0
    assert await settings.get("order.min_total") == 0


async def test_overrides_are_scoped_to_the_store():
    settings, _ = make_settings()
    await settings.set("order.min_total", 1000, "s1")
    assert await settings.get("order.min_total", "s2") == 0


async def test_set_and_reset_are_audit_logged_with_before_and_after_values():
    settings, audit_repo = make_settings()
    await settings.set("auth.access_ttl_minutes", 30)
    await settings.reset("auth.access_ttl_minutes")
    rows = [(r.action, r.entity, r.entity_id, r.before, r.after) for r in audit_repo.rows]
    key = "auth.access_ttl_minutes"
    assert rows == [
        ("settings.update", "setting", key, {"key": key, "value": 15}, {"key": key, "value": 30}),
        ("settings.reset", "setting", key, {"key": key, "value": 30}, {"key": key, "value": 15}),
    ]
    assert audit_repo.rows[0].actor_id == "u1"


async def test_resetting_a_setting_without_override_writes_no_audit_row():
    settings, audit_repo = make_settings()
    assert await settings.reset("auth.access_ttl_minutes") == 15
    assert audit_repo.rows == []


async def test_order_min_total_is_capped_at_one_hundred_million_som():
    settings, _ = make_settings()
    await settings.set("order.min_total", 100_000_000)
    with pytest.raises(DomainError) as exc:
        await settings.set("order.min_total", 100_000_001)
    assert error_of(exc) == ("settings.out_of_range", {"order.min_total": "out_of_range"})


async def test_secrets_come_from_environment_and_list_hides_the_value():
    settings, _ = make_settings(env={"TELEGRAM_BOT_TOKEN": "123:abc"})
    assert await settings.get("telegram.bot_token") == "123:abc"
    views = {v.definition.key: v for v in await settings.list()}
    assert (views["telegram.bot_token"].value, views["telegram.bot_token"].is_set) == (None, True)
    assert views["voice.aisha_api_key"].is_set is False
    assert all(v.value is None for v in views.values() if v.definition.secret)


async def test_secret_cannot_be_reset_and_is_never_audited():
    settings, audit_repo = make_settings(env={"TELEGRAM_BOT_TOKEN": "123:abc"})
    with pytest.raises(DomainError) as exc:
        await settings.reset("telegram.bot_token")
    assert exc.value.code == "settings.secret_read_only"
    assert audit_repo.rows == []


def test_every_registry_entry_has_english_label_description_and_known_group():
    for key, definition in REGISTRY.items():
        assert key == definition.key
        assert re.fullmatch(r"[a-z]+\.[a-z0-9_]+", key), key
        assert definition.label.strip(), key
        assert definition.label.isascii(), key
        assert definition.description.strip(), key
        assert definition.description.isascii(), key
        assert definition.group in GROUPS, key
        if definition.secret:
            assert definition.env_var, key
        if definition.type is SettingType.ENUM:
            assert definition.default in definition.options, key


def test_registry_defaults_pass_their_own_validation():
    for definition in REGISTRY.values():
        if not definition.env_only:
            assert coerce(definition, definition.default) == definition.default


def test_registered_money_settings_are_integer_som():
    money = [d for d in REGISTRY.values() if d.key in {"order.min_total"}]
    assert money
    assert all(d.type is SettingType.INT and d.min == 0 for d in money)


def keys_read_in_source() -> set[str]:
    found: set[str] = set()
    for path in APP.rglob("*.py"):
        found.update(SETTINGS_READ.findall(path.read_text()))
    return found


def test_source_only_reads_registered_settings():
    keys = keys_read_in_source()
    assert "auth.access_ttl_minutes" in keys
    assert sorted(keys - REGISTRY.keys()) == []


def test_source_scan_would_catch_an_unregistered_key():
    source = 'await self.settings.get(\n    "orders.not_registered", store_id)'
    assert set(SETTINGS_READ.findall(source)) - REGISTRY.keys() == {"orders.not_registered"}
