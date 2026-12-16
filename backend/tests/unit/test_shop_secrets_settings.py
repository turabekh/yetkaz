import pytest

from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.settings.errors import InvalidValue, SecretReadOnly
from app.core.settings.fakes import FakeCipher, FakeEnvironment, InMemoryConfigRepo
from app.core.settings.registry import REGISTRY
from app.core.settings.service import SettingsService
from app.infra.secret_cipher import FernetSecretCipher

MAIN = "store-main"
OTHER = "store-other"
TOKEN = "123456789:" + "A" * 35
ENV = {
    "TELEGRAM_BOT_TOKEN": "111111111:" + "E" * 35,
    "CLICK_SERVICE_ID": "env-service",
    "ELEVENLABS_API_KEY": "platform-voice-key",
}


def build() -> tuple[SettingsService, InMemoryConfigRepo, InMemoryAuditRepo]:
    from datetime import UTC, datetime

    clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
    audit_repo = InMemoryAuditRepo()
    audit = AuditService(audit_repo, clock, AuditContext(actor_id=None, store_id=MAIN))
    repo = InMemoryConfigRepo()

    async def fallback() -> str | None:
        return MAIN

    service = SettingsService(
        repo, FakeEnvironment(ENV), clock, audit, cipher=FakeCipher(), fallback_store=fallback
    )
    return service, repo, audit_repo


def test_cipher_round_trips_and_detects_tampering_and_a_different_key() -> None:
    cipher = FernetSecretCipher("k" * 40)
    token = cipher.encrypt(TOKEN)
    assert TOKEN not in token
    assert cipher.decrypt(token) == TOKEN
    flipped = token[:-6] + ("A" if token[-6] != "A" else "B") + token[-5:]
    with pytest.raises(ValueError, match="failed authentication"):
        cipher.decrypt(flipped)
    with pytest.raises(ValueError, match="failed authentication"):
        FernetSecretCipher("z" * 40).decrypt(token)


def test_the_shop_scoped_settings_are_marked_in_the_registry() -> None:
    shop = {d.key for d in REGISTRY.values() if d.shop_scoped}
    assert shop == {
        "telegram.bot_token",
        "telegram.bot_username",
        "delivery.yandex_token",
        "payments.click_secret_key",
        "payments.click_service_id",
        "payments.click_merchant_id",
        "payments.click_merchant_user_id",
        "payments.payme_secret_key",
        "payments.payme_merchant_id",
        "payments.payme_login",
    }
    platform = {d.key for d in REGISTRY.values() if d.platform_only and d.secret}
    assert platform == {
        "system.secret_key",
        "voice.elevenlabs_api_key",
        "voice.aisha_api_key",
        "voice.anthropic_api_key",
    }


async def test_get_precedence_shop_value_then_environment_only_for_the_fallback_shop() -> None:
    service, _, _ = build()
    assert await service.get("telegram.bot_token", MAIN) == ENV["TELEGRAM_BOT_TOKEN"]
    assert await service.get("telegram.bot_token", OTHER) is None
    assert await service.get("payments.click_service_id", OTHER) is None
    await service.set("telegram.bot_token", TOKEN, OTHER)
    await service.set("telegram.bot_token", "  " + TOKEN.replace("A", "B") + " ", MAIN)
    assert await service.get("telegram.bot_token", OTHER) == TOKEN
    assert await service.get("telegram.bot_token", MAIN) == TOKEN.replace("A", "B")
    assert await service.get("voice.elevenlabs_api_key", MAIN) == "platform-voice-key"
    assert await service.get("voice.elevenlabs_api_key", OTHER) == "platform-voice-key"


async def test_a_shop_secret_is_stored_encrypted_and_never_reaches_views_or_audit() -> None:
    service, repo, audit_repo = build()
    await service.set("telegram.bot_token", TOKEN, OTHER)
    stored = repo.rows[(OTHER, "telegram.bot_token")].value
    assert stored.startswith("enc:v1:")
    assert TOKEN not in stored
    view = await service.one("telegram.bot_token", OTHER)
    assert (view.value, view.is_set, view.source, view.hint) == (None, True, "shop", "\u2026AAAA")
    assert TOKEN not in repr(audit_repo.rows)
    assert audit_repo.rows[-1].after == {"key": "telegram.bot_token", "changed": True}
    await service.reset("telegram.bot_token", OTHER)
    assert audit_repo.rows[-1].after == {"key": "telegram.bot_token", "cleared": True}
    cleared = await service.one("telegram.bot_token", OTHER)
    assert (cleared.is_set, cleared.source, cleared.hint) == (False, "none", None)


async def test_views_show_the_environment_source_only_to_the_fallback_shop() -> None:
    service, _, _ = build()
    main = await service.one("telegram.bot_token", MAIN)
    assert (main.value, main.is_set, main.source) == (None, True, "environment")
    ids = await service.one("payments.click_service_id", MAIN)
    assert (ids.value, ids.source) == ("env-service", "environment")
    other = await service.one("payments.click_service_id", OTHER)
    assert (other.value, other.is_set, other.source) == (None, False, "none")


async def test_platform_settings_show_only_that_they_are_set() -> None:
    service, _, _ = build()
    view = await service.one("voice.elevenlabs_api_key", OTHER)
    assert (view.value, view.is_set, view.hint) == (None, True, None)
    assert view.definition.visible_scope == "platform"
    with pytest.raises(SecretReadOnly):
        await service.set("voice.elevenlabs_api_key", "x" * 20, OTHER)


async def test_a_short_secret_has_no_hint_and_a_plain_id_is_stored_plainly() -> None:
    service, repo, _ = build()
    await service.set("payments.click_secret_key", "short", OTHER)
    assert (await service.one("payments.click_secret_key", OTHER)).hint is None
    await service.set("payments.click_service_id", " 4455 ", OTHER)
    assert repo.rows[(OTHER, "payments.click_service_id")].value == "4455"
    assert await service.get("payments.click_service_id", OTHER) == "4455"


async def test_a_malformed_bot_token_is_refused_as_invalid() -> None:
    service, repo, _ = build()
    with pytest.raises(InvalidValue) as raised:
        await service.set("telegram.bot_token", "not-a-token", OTHER)
    assert raised.value.fields == {"telegram.bot_token": "invalid"}
    assert repo.rows == {}
