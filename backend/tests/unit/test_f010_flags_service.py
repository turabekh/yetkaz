import os
import re
from pathlib import Path

import pytest

from app.core.accounts.entities import Store
from app.core.accounts.fakes import InMemoryStoreRepo
from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.errors import DomainError
from app.core.flags.fakes import InMemoryFlagRepo
from app.core.flags.registry import REGISTRY
from app.core.flags.service import FlagsService

APP = Path(__file__).resolve().parents[2] / "app"
FLAG_READ = re.compile(r"\bflags\.is_on\(\s*[\"']([^\"']+)[\"']")
FRONTEND_KEYS = Path(os.environ.get("REPO_DIR", "/repo")) / "frontend/src/core/flags/keys.ts"
QUOTED = re.compile(r"[\"']([a-z]+\.[a-z0-9_]+)[\"']")
STORE = "s1"
INITIAL_FLAGS = {
    "admin.dev_page",
    "auth.sms_otp",
    "pay.click",
    "pay.payme",
    "delivery.yandex_api",
    "voice.auto_propose",
    "voice.app_mic",
    "voice.orders",
    "pos.enabled",
    "orders.enabled",
}


def make_flags(stores=None):
    clock = FixedClock()
    audit_repo = InMemoryAuditRepo()
    audit = AuditService(audit_repo, clock, AuditContext(STORE, "u1", None, None))
    service = FlagsService(InMemoryFlagRepo(), stores or InMemoryStoreRepo(), clock, audit)
    return service, audit_repo


async def test_registered_flag_is_off_by_default():
    flags, _ = make_flags()
    assert await flags.is_on("pay.click", STORE) is False


async def test_using_an_unregistered_flag_raises_unknown_key():
    flags, _ = make_flags()
    with pytest.raises(DomainError) as exc:
        await flags.is_on("nope.missing", STORE)
    assert (exc.value.code, exc.value.status) == ("flags.unknown_key", 404)
    assert exc.value.fields == {"nope.missing": "unknown_key"}


async def test_setting_an_unregistered_flag_raises_unknown_key():
    flags, audit_repo = make_flags()
    with pytest.raises(DomainError) as exc:
        await flags.set("nope.missing", True)
    assert exc.value.code == "flags.unknown_key"
    assert audit_repo.rows == []


async def test_override_turns_a_flag_on_and_reset_returns_the_default():
    flags, _ = make_flags()
    await flags.set("pay.click", True)
    assert await flags.is_on("pay.click", STORE) is True
    assert await flags.reset("pay.click") is False
    assert await flags.is_on("pay.click", STORE) is False


async def test_overrides_are_scoped_to_the_store():
    flags, _ = make_flags()
    await flags.set("pos.enabled", True, "s1")
    assert await flags.is_on("pos.enabled", "s2") is False


async def test_toggle_and_reset_are_audit_logged_with_before_and_after():
    flags, audit_repo = make_flags()
    await flags.set("voice.app_mic", True)
    await flags.reset("voice.app_mic")
    key = "voice.app_mic"
    rows = [(r.action, r.entity, r.entity_id, r.before, r.after) for r in audit_repo.rows]
    assert rows == [
        (
            "flags.update",
            "flag",
            key,
            {"key": key, "enabled": False},
            {"key": key, "enabled": True},
        ),
        ("flags.reset", "flag", key, {"key": key, "enabled": True}, {"key": key, "enabled": False}),
    ]
    assert audit_repo.rows[0].actor_id == "u1"


async def test_resetting_a_flag_without_override_writes_no_audit_row():
    flags, audit_repo = make_flags()
    assert await flags.reset("pay.payme") is False
    assert audit_repo.rows == []


async def test_list_shows_who_changed_a_flag_and_when():
    flags, _ = make_flags()
    flags.repo.usernames["u1"] = "zara"
    await flags.set("pay.click", True)
    views = {v.definition.key: v for v in await flags.list()}
    click = views["pay.click"]
    assert (click.enabled, click.overridden, click.updated_by_username) == (True, True, "zara")
    assert click.updated_at is not None
    assert views["pay.payme"].overridden is False


async def test_public_flags_are_plain_booleans_for_the_main_store():
    stores = InMemoryStoreRepo()
    await stores.add(Store(id=STORE, name="Shop", slug="main"))
    flags, _ = make_flags(stores)
    await flags.set("pay.click", True)
    public = await flags.public()
    assert public.keys() == REGISTRY.keys()
    assert public["pay.click"] is True
    assert all(isinstance(value, bool) for value in public.values())


async def test_public_flags_fall_back_to_defaults_before_the_store_exists():
    flags, _ = make_flags()
    assert await flags.public() == {key: d.default for key, d in REGISTRY.items()}


def test_registry_holds_the_initial_flags_switched_off():
    assert set(REGISTRY) == INITIAL_FLAGS
    assert {d.key for d in REGISTRY.values() if d.default} == {"orders.enabled"}


def test_every_flag_has_an_english_label_and_description():
    for key, definition in REGISTRY.items():
        assert key == definition.key
        assert re.fullmatch(r"[a-z]+\.[a-z0-9_]+", key), key
        assert definition.label.strip(), key
        assert definition.label.isascii(), key
        assert definition.description.strip(), key
        assert definition.description.isascii(), key


def keys_read_in_source() -> set[str]:
    found: set[str] = set()
    for path in APP.rglob("*.py"):
        found.update(FLAG_READ.findall(path.read_text()))
    return found


def test_source_only_reads_registered_flags():
    assert sorted(keys_read_in_source() - REGISTRY.keys()) == []


def test_source_scan_would_catch_an_unregistered_flag():
    source = 'if await self.flags.is_on(\n    "pay.not_registered", store_id):'
    assert set(FLAG_READ.findall(source)) - REGISTRY.keys() == {"pay.not_registered"}


def test_frontend_flag_keys_match_the_backend_registry():
    assert FRONTEND_KEYS.exists(), f"{FRONTEND_KEYS} is missing; check REPO_DIR and the /repo mount"
    keys = set(QUOTED.findall(FRONTEND_KEYS.read_text()))
    assert keys == set(REGISTRY)
