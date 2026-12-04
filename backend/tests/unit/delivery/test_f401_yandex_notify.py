from dataclasses import replace

import pytest

from app.core.delivery.errors import DeliveryYandexApiUnavailable
from app.core.delivery.providers import (
    FakeDeliveryProvider,
    YandexApiProvider,
    YandexManualProvider,
    yandex_provider,
)
from app.core.delivery.tracking import TrackingNotifier, TrackingOutcome, TrackingTarget
from app.core.messaging.fakes import FakeMessenger, SentMessage
from app.core.messaging.ports import RecipientUnreachable

URL = "https://go.yandex/route/abc"


class Settings:
    def __init__(self, **values):
        self.values = {
            "notify.enabled": True,
            "notify.yandex_tracking_uz": "#{number} kuzatish: {url}",
            "notify.yandex_tracking_ru": "#{number} отслеживание: {url}",
            "telegram.webapp_url": "https://app.example.uz",
            "notify.view_button_uz": "Buyurtma",
            "notify.view_button_ru": "Заказ",
            "delivery.yandex_mode": "manual",
        }
        self.values.update(values)

    async def get(self, key, store_id):
        return self.values.get(key)


class Repo:
    def __init__(self, target):
        self.found = target
        self.marked = []

    async def target(self, store_id, delivery_id):
        return self.found

    async def mark_notified(self, store_id, delivery_id, url):
        self.marked.append(url)
        self.found = replace(self.found, notified_url=url)


def target(**changes):
    base = TrackingTarget("d1", "o1", 42, "yandex", "assigned", URL, None, 555, "uz")
    return replace(base, **changes)


async def test_tracking_message_has_number_url_and_order_button():
    messenger = FakeMessenger()
    repo = Repo(target())
    outcome = await TrackingNotifier(repo, Settings(), messenger).notify("s", "d1", URL)
    assert outcome is TrackingOutcome.SENT
    sent = messenger.outbox[0]
    assert isinstance(sent, SentMessage)
    assert sent.chat_id == 555
    assert sent.text == f"#42 kuzatish: {URL}"
    button = sent.keyboard.rows[0][0]
    assert button.webapp_url == "https://app.example.uz/orders/o1"


async def test_tracking_message_is_sent_once_per_link():
    messenger = FakeMessenger()
    notifier = TrackingNotifier(Repo(target()), Settings(), messenger)
    await notifier.notify("s", "d1", URL)
    again = await notifier.notify("s", "d1", URL)
    assert again is TrackingOutcome.SKIPPED
    assert len(messenger.outbox) == 1


async def test_stale_link_payload_is_skipped():
    messenger = FakeMessenger()
    notifier = TrackingNotifier(Repo(target()), Settings(), messenger)
    assert await notifier.notify("s", "d1", "https://go.yandex/old") is TrackingOutcome.SKIPPED
    assert messenger.outbox == []


async def test_russian_customer_gets_russian_text_without_button_when_no_webapp():
    messenger = FakeMessenger()
    notifier = TrackingNotifier(
        Repo(target(locale="ru")), Settings(**{"telegram.webapp_url": ""}), messenger
    )
    await notifier.notify("s", "d1", URL)
    assert messenger.outbox[0].text.startswith("#42 отслеживание")
    assert messenger.outbox[0].keyboard is None


@pytest.mark.parametrize(
    ("settings", "found"),
    [
        ({"notify.enabled": False}, target()),
        ({}, target(telegram_id=None)),
        ({}, target(status="cancelled")),
        ({}, target(provider="own")),
    ],
)
async def test_tracking_message_skipped_when_off_or_no_telegram_or_inactive(settings, found):
    messenger = FakeMessenger()
    outcome = await TrackingNotifier(Repo(found), Settings(**settings), messenger).notify(
        "s", "d1", URL
    )
    assert outcome is TrackingOutcome.SKIPPED
    assert messenger.outbox == []


async def test_blocked_bot_marks_failed_without_raising_so_no_retry():
    messenger = FakeMessenger()
    messenger.fail_with = RecipientUnreachable("blocked")
    repo = Repo(target())
    outcome = await TrackingNotifier(repo, Settings(), messenger).notify("s", "d1", URL)
    assert outcome is TrackingOutcome.FAILED
    assert repo.marked == [URL]


async def test_provider_selection_manual_api_without_token_refused_and_api_with_token():
    assert isinstance(await yandex_provider(Settings(), "s"), YandexManualProvider)
    with pytest.raises(DeliveryYandexApiUnavailable):
        await yandex_provider(Settings(**{"delivery.yandex_mode": "api"}), "s")
    with pytest.raises(DeliveryYandexApiUnavailable):
        await yandex_provider(
            Settings(**{"delivery.yandex_mode": "api", "delivery.yandex_token": "  "}), "s"
        )
    api = await yandex_provider(
        Settings(**{"delivery.yandex_mode": "api", "delivery.yandex_token": "tok"}), "s"
    )
    assert isinstance(api, YandexApiProvider)


async def test_fake_provider_records_bookings():
    fake = FakeDeliveryProvider()
    booking = await fake.book("o1", None, "ext", 15000)
    assert fake.booked == ["o1"]
    assert booking.tracking_url == "https://go.yandex/fake"
