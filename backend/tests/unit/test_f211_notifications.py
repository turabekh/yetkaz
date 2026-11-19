from dataclasses import replace

import pytest

from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.jobs.entities import JobContext
from app.core.messaging.fakes import FakeMessenger
from app.core.messaging.ports import MessageRejected, RecipientUnreachable
from app.core.notifications.service import (
    TELEGRAM_TEXT_LIMIT,
    NotificationService,
    NotificationStatus,
    NotifyTarget,
    order_notify_handler,
    order_page_url,
    render,
)
from app.core.settings.entities import GROUPS, is_order_template
from app.core.settings.errors import InvalidType, OutOfRange
from app.core.settings.fakes import FakeEnvironment, InMemoryConfigRepo
from app.core.settings.registry import NOTIFY_TEMPLATES, REGISTRY
from app.core.settings.service import SettingsService

STORE = "00000000-0000-7000-8000-000000000001"


class FakeNotificationRepo:
    def __init__(self, targets):
        self.targets = {t.event_id: t for t in targets}
        self.rows = {}

    async def target(self, store_id, event_id):
        return self.targets.get(event_id)

    async def for_event(self, store_id, event_id):
        return self.rows.get(event_id)

    async def save(self, notification):
        self.rows[notification.order_event_id] = notification

    async def for_order(self, store_id, order_id):
        return list(self.rows.values())


def make_target(**changes):
    target = NotifyTarget(
        event_id="e1",
        event="place",
        order_id="o1",
        order_number=1001,
        order_total=125000,
        to_status="confirmed",
        note=None,
        customer_id="c1",
        telegram_id=555,
        locale="uz",
    )
    return replace(target, **changes)


def make_service(*targets):
    clock = FixedClock()
    audit = AuditService(InMemoryAuditRepo(), clock, AuditContext(STORE, "u1", None, None))
    settings = SettingsService(InMemoryConfigRepo(), FakeEnvironment({}), clock, audit, REGISTRY)
    repo = FakeNotificationRepo(targets or (make_target(),))
    messenger = FakeMessenger()
    return NotificationService(repo, settings, messenger, clock), repo, messenger, settings


def test_notifications_group_and_templates_are_registered_for_each_status_and_locale():
    assert "notifications" in GROUPS
    assert REGISTRY["notify.enabled"].default is True
    for status in (
        "confirmed",
        "picking",
        "packed",
        "out_for_delivery",
        "delivered",
        "delivery_failed",
        "cancelled",
    ):
        for locale in ("uz", "ru"):
            entry = REGISTRY[f"notify.{status}_{locale}"]
            assert entry.group == "notifications"
            assert is_order_template(entry.default)
    assert "awaiting_customer" not in NOTIFY_TEMPLATES


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("Buyurtma №{number}, jami {total} so\u2018m", True),
        ("{shop}: {status} {reason}", True),
        ("Literal {{braces}} kept", True),
        ("Unknown {customer}", False),
        ("Attribute {number.real}", False),
        ("Index {number[0]}", False),
        ("Unbalanced {number", False),
        ("Stray } brace", False),
        ("<b>html</b>", False),
        ("   ", False),
    ],
)
def test_template_validation_accepts_only_known_fields_and_balanced_braces(text, ok):
    assert is_order_template(text) is ok


async def test_saving_a_template_with_an_unknown_field_is_refused():
    _, _, _, settings = make_service()
    with pytest.raises(InvalidType):
        await settings.set("notify.confirmed_uz", "Salom {name}", STORE)
    await settings.set("notify.confirmed_uz", "Salom №{number}", STORE)
    assert await settings.get("notify.confirmed_uz", STORE) == "Salom №{number}"


def test_rendering_fills_known_fields_blanks_missing_and_unescapes_braces():
    assert render("№{number} {{x}} {reason}", {"number": "7"}) == "№7 {x}"


async def test_status_change_sends_uzbek_template_with_number_and_total():
    service, _, messenger, _ = make_service()
    result = await service.notify(STORE, "e1")
    assert result.status is NotificationStatus.SENT
    [message] = messenger.sent()
    assert message.chat_id == 555
    assert message.text == "Buyurtmangiz №1001 qabul qilindi. Jami: 125 000 so\u2018m."
    assert message.keyboard is None


async def test_russian_customer_gets_russian_template_and_edited_text_is_used():
    service, _, messenger, settings = make_service(make_target(locale="ru"))
    await settings.set("notify.confirmed_ru", "Заказ {number}: {status}", STORE)
    await service.notify(STORE, "e1")
    assert messenger.sent()[0].text == "Заказ 1001: Принят"


async def test_unknown_locale_falls_back_to_uzbek():
    service, _, messenger, _ = make_service(make_target(locale="en"))
    await service.notify(STORE, "e1")
    assert messenger.sent()[0].text.startswith("Buyurtmangiz")


async def test_cancel_message_includes_reason():
    service, _, messenger, _ = make_service(
        make_target(to_status="cancelled", event="cancel", note="Mahsulot tugadi")
    )
    await service.notify(STORE, "e1")
    assert messenger.sent()[0].text == "Buyurtmangiz №1001 bekor qilindi. Mahsulot tugadi"


async def test_webapp_button_opens_order_page_when_webapp_url_set():
    service, _, messenger, settings = make_service()
    await settings.set("telegram.webapp_url", "https://shop.example.uz/app/", STORE)
    await service.notify(STORE, "e1")
    keyboard = messenger.sent()[0].keyboard
    assert keyboard.inline
    [[button]] = keyboard.rows
    assert button.text == "Buyurtmani ko\u2018rish"
    assert button.webapp_url == "https://shop.example.uz/app/orders/o1"


@pytest.mark.parametrize(
    ("target", "disabled", "reason"),
    [
        (make_target(), True, "disabled"),
        (make_target(to_status="awaiting_customer"), False, "no_template"),
        (make_target(telegram_id=None), False, "no_telegram"),
    ],
)
async def test_skipped_notifications_record_reason_and_send_nothing(target, disabled, reason):
    service, _, messenger, settings = make_service(target)
    if disabled:
        await settings.set("notify.enabled", False, STORE)
    result = await service.notify(STORE, "e1")
    assert result.status is NotificationStatus.SKIPPED
    assert result.error == reason
    assert messenger.sent() == []


async def test_missing_event_is_skipped():
    service, _, messenger, _ = make_service()
    result = await service.notify(STORE, "missing")
    assert result.status is NotificationStatus.SKIPPED
    assert messenger.sent() == []


async def test_retrying_a_sent_event_does_not_send_twice():
    service, _, messenger, _ = make_service()
    await service.notify(STORE, "e1")
    await service.notify(STORE, "e1")
    assert len(messenger.sent()) == 1


async def test_blocked_bot_is_recorded_failed_without_raising_so_job_does_not_retry():
    service, repo, messenger, _ = make_service()
    messenger.fail_with = RecipientUnreachable("Forbidden: bot was blocked by the user")
    result = await service.notify(STORE, "e1")
    assert result.status is NotificationStatus.FAILED
    assert "blocked" in result.error
    assert repo.rows["e1"].status is NotificationStatus.FAILED


async def test_network_error_propagates_so_job_retries_then_sends_once():
    service, repo, messenger, _ = make_service()
    messenger.fail_with = ConnectionError("network down")
    with pytest.raises(ConnectionError):
        await service.notify(STORE, "e1")
    assert "e1" not in repo.rows
    messenger.fail_with = None
    result = await service.notify(STORE, "e1")
    assert result.status is NotificationStatus.SENT


async def test_order_notify_job_handler_sends_through_service():
    from contextlib import asynccontextmanager

    service, _, messenger, _ = make_service()

    @asynccontextmanager
    async def unit_of_work():
        yield object()

    handler = order_notify_handler(lambda session: service, unit_of_work)
    context = JobContext("j1", STORE, 1, FixedClock().now())
    await handler({"order_id": "o1", "event_id": "e1"}, context)
    assert len(messenger.sent()) == 1


async def test_override_to_cancelled_sends_no_reason():
    service, _, messenger, _ = make_service(
        make_target(to_status="cancelled", event="override", note="Admin fixed a mistake")
    )
    await service.notify(STORE, "e1")
    assert messenger.sent()[0].text == "Buyurtmangiz №1001 bekor qilindi."


async def test_saving_a_template_longer_than_3000_characters_is_refused():
    _, _, _, settings = make_service()
    with pytest.raises(OutOfRange):
        await settings.set("notify.confirmed_uz", "a" * 3001, STORE)
    await settings.set("notify.confirmed_uz", "a" * 3000, STORE)


def test_rendered_text_is_cut_to_the_telegram_limit():
    assert len(render("{reason}", {"reason": "x" * 5000})) == TELEGRAM_TEXT_LIMIT


async def test_template_that_renders_empty_is_skipped_with_empty_text():
    service, _, messenger, settings = make_service()
    await settings.set("notify.confirmed_uz", "{reason}", STORE)
    result = await service.notify(STORE, "e1")
    assert result.status is NotificationStatus.SKIPPED
    assert result.error == "empty_text"
    assert messenger.sent() == []


async def test_rejected_message_is_recorded_failed_without_raising():
    service, _, messenger, _ = make_service()
    messenger.fail_with = MessageRejected("Bad Request: message is too long")
    result = await service.notify(STORE, "e1")
    assert result.status is NotificationStatus.FAILED
    assert result.error == "rejected: Bad Request: message is too long"


async def test_status_word_and_view_button_come_from_settings():
    service, _, messenger, settings = make_service()
    await settings.set("notify.confirmed_uz", "{status}", STORE)
    await settings.set("notify.word_confirmed_uz", "Yangi", STORE)
    await settings.set("notify.view_button_uz", "Ochish", STORE)
    await settings.set("telegram.webapp_url", "https://shop.example.uz", STORE)
    await service.notify(STORE, "e1")
    [message] = messenger.sent()
    assert message.text == "Yangi"
    assert message.keyboard.rows[0][0].text == "Ochish"
    assert REGISTRY["notify.view_button_ru"].default == "Посмотреть заказ"


@pytest.mark.parametrize(
    ("base", "url"),
    [
        ("https://shop.example.uz", "https://shop.example.uz/orders/o1"),
        ("https://shop.example.uz/app/", "https://shop.example.uz/app/orders/o1"),
        ("https://shop.example.uz/app?x=1", None),
        ("https://shop.example.uz/app#top", None),
        ("http://shop.example.uz", None),
        ("", None),
    ],
)
def test_order_page_url_refuses_bases_with_query_fragment_or_no_https(base, url):
    assert order_page_url(base, "o1") == url


async def test_webapp_base_with_query_gives_no_button():
    service, _, messenger, settings = make_service()
    await settings.set("telegram.webapp_url", "https://shop.example.uz/app?x=1", STORE)
    await service.notify(STORE, "e1")
    assert messenger.sent()[0].keyboard is None


def unit_of_work_stub():
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def unit_of_work():
        yield object()

    return unit_of_work


@pytest.mark.parametrize(("attempt", "recorded"), [(1, False), (5, True)])
async def test_last_job_attempt_records_failed_notification_before_reraising(attempt, recorded):
    service, repo, messenger, settings = make_service()
    await settings.set("system.job_max_attempts", 5, STORE)
    messenger.fail_with = ConnectionError("network down")
    handler = order_notify_handler(lambda session: service, unit_of_work_stub())
    with pytest.raises(ConnectionError):
        await handler({"event_id": "e1"}, JobContext("j1", STORE, attempt, FixedClock().now()))
    if recorded:
        assert repo.rows["e1"].status is NotificationStatus.FAILED
        assert repo.rows["e1"].error == "gave_up: network down"
    else:
        assert "e1" not in repo.rows
