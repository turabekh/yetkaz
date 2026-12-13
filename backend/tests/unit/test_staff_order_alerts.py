from dataclasses import dataclass

import pytest

from app.core.accounts.entities import Role
from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.messaging.fakes import FakeMessenger
from app.core.messaging.ports import MessageRejected, RecipientUnreachable
from app.core.notifications.staff_alerts import (
    StaffAlertOrder,
    StaffAlertService,
    StaffRecipient,
    staff_alert_dedupe_key,
)
from app.core.settings.errors import InvalidType
from app.core.settings.fakes import FakeEnvironment, InMemoryConfigRepo
from app.core.settings.registry import REGISTRY
from app.core.settings.service import SettingsService

STORE = "00000000-0000-7000-8000-000000000001"


@dataclass(frozen=True)
class FakeUser:
    telegram_id: int | None
    roles: frozenset[Role]
    active: bool = True
    locale: str | None = "uz"


class FakeStaffAlertRepo:
    def __init__(self, users, order=None):
        self.users = users
        self.order_row = order

    async def order(self, store_id, order_id):
        return self.order_row

    async def recipients(self, store_id, roles):
        return [
            StaffRecipient(f"u{user.telegram_id}", user.telegram_id, user.locale)
            for user in self.users
            if user.active and user.telegram_id is not None and user.roles & roles
        ]


class FlakyMessenger(FakeMessenger):
    def __init__(self, failing):
        super().__init__()
        self.failing = failing

    async def send(self, chat_id, text, keyboard=None):
        if chat_id in self.failing:
            raise self.failing[chat_id]
        return await super().send(chat_id, text, keyboard)


def confirmed_order(status="confirmed"):
    return StaffAlertOrder(number=1042, total=125000, status=status, items=3)


def staff():
    return [
        FakeUser(1, frozenset({Role.OPERATOR})),
        FakeUser(2, frozenset({Role.PICKER})),
        FakeUser(3, frozenset({Role.ADMIN})),
        FakeUser(4, frozenset({Role.OWNER})),
        FakeUser(5, frozenset({Role.CUSTOMER})),
        FakeUser(6, frozenset({Role.COURIER})),
        FakeUser(7, frozenset({Role.CASHIER})),
        FakeUser(None, frozenset({Role.OPERATOR})),
        FakeUser(8, frozenset({Role.PICKER}), active=False),
    ]


def make_service(users=None, order=None, messenger=None):
    clock = FixedClock()
    audit = AuditService(InMemoryAuditRepo(), clock, AuditContext(STORE, "u1", None, None))
    settings = SettingsService(InMemoryConfigRepo(), FakeEnvironment({}), clock, audit, REGISTRY)
    repo = FakeStaffAlertRepo(staff() if users is None else users, order or confirmed_order())
    outbox = messenger or FakeMessenger()
    return StaffAlertService(repo, settings, outbox), settings, outbox


def chats(messenger):
    return sorted(message.chat_id for message in messenger.sent())


async def test_new_order_alerts_operators_pickers_and_admins_with_telegram_only():
    service, _, messenger = make_service()
    assert await service.alert(STORE, "o1") == 4
    assert chats(messenger) == [1, 2, 3, 4]


async def test_alert_text_fills_number_items_and_formatted_total():
    service, _, messenger = make_service(users=[FakeUser(1, frozenset({Role.OPERATOR}))])
    await service.alert(STORE, "o1")
    assert messenger.sent()[0].text == (
        "\U0001f6d2 Yangi buyurtma №1042\n3 ta mahsulot · 125 000 so\u2018m"
    )


async def test_include_admins_off_alerts_only_operators_and_pickers():
    service, settings, messenger = make_service()
    await settings.set("orders.staff_alert_include_admins", False, STORE)
    assert await service.alert(STORE, "o1") == 2
    assert chats(messenger) == [1, 2]


async def test_disabled_staff_alert_sends_nothing():
    service, settings, messenger = make_service()
    await settings.set("orders.staff_alert_enabled", False, STORE)
    assert await service.alert(STORE, "o1") == 0
    assert messenger.sent() == []


@pytest.mark.parametrize("status", ["picking", "packed", "cancelled", "delivered"])
async def test_order_no_longer_confirmed_sends_nothing(status):
    service, _, messenger = make_service(order=confirmed_order(status))
    assert await service.alert(STORE, "o1") == 0
    assert messenger.sent() == []


async def test_missing_order_sends_nothing():
    service, _, messenger = make_service()
    service.repo.order_row = None
    assert await service.alert(STORE, "o1") == 0
    assert messenger.sent() == []


async def test_russian_staff_get_russian_template_and_unknown_locale_falls_back_to_uzbek():
    users = [
        FakeUser(1, frozenset({Role.OPERATOR}), locale="ru"),
        FakeUser(2, frozenset({Role.PICKER}), locale="en"),
    ]
    service, settings, messenger = make_service(users=users)
    await settings.set("orders.staff_alert_uz", "UZ {number}", STORE)
    await service.alert(STORE, "o1")
    texts = {m.chat_id: m.text for m in messenger.sent()}
    assert texts == {1: "\U0001f6d2 Новый заказ №1042\n3 поз. · 125 000 сум", 2: "UZ 1042"}


async def test_one_unreachable_or_rejected_chat_does_not_block_the_others():
    messenger = FlakyMessenger({1: RecipientUnreachable("blocked"), 3: MessageRejected("bad")})
    service, _, _ = make_service(messenger=messenger)
    assert await service.alert(STORE, "o1") == 2
    assert chats(messenger) == [2, 4]


async def test_unexpected_error_for_one_recipient_does_not_raise_and_others_still_receive():
    messenger = FlakyMessenger({1: RuntimeError("network"), 2: TimeoutError("slow")})
    service, _, _ = make_service(messenger=messenger)
    assert await service.alert(STORE, "o1") == 2
    assert chats(messenger) == [3, 4]


async def test_user_with_several_alert_roles_gets_one_message():
    users = [FakeUser(1, frozenset({Role.OPERATOR, Role.PICKER, Role.ADMIN}))]
    service, _, messenger = make_service(users=users)
    assert await service.alert(STORE, "o1") == 1
    assert chats(messenger) == [1]


async def test_staff_alert_template_accepts_only_number_total_items():
    _, settings, _ = make_service()
    with pytest.raises(InvalidType):
        await settings.set("orders.staff_alert_uz", "Buyurtma {reason}", STORE)
    with pytest.raises(InvalidType):
        await settings.set("orders.staff_alert_ru", "Заказ {number", STORE)
    await settings.set("orders.staff_alert_ru", "Заказ {number} {items} {total}", STORE)


def test_staff_alert_settings_are_registered_in_the_notifications_group():
    for key in (
        "orders.staff_alert_enabled",
        "orders.staff_alert_include_admins",
        "orders.staff_alert_uz",
        "orders.staff_alert_ru",
    ):
        assert REGISTRY[key].group == "notifications"
        assert REGISTRY[key].label
        assert REGISTRY[key].description
    assert REGISTRY["orders.staff_alert_enabled"].default is True
    assert REGISTRY["orders.staff_alert_include_admins"].default is True


def test_staff_alert_dedupe_key_is_per_order():
    assert staff_alert_dedupe_key("o1") == "order.staff_alert:o1"
