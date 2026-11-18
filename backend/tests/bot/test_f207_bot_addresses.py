from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta

import pytest
from aiogram import Bot

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.accounts.address_drafts import AddressDraftService
from app.core.accounts.addresses import AddressService
from app.core.accounts.entities import User
from app.core.accounts.errors import AddressContactNotOwn, TelegramAccountTaken
from app.core.accounts.fakes import InMemoryUserRepo
from app.core.accounts.service import FULL_NAME_MAX, new_telegram_customer
from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.messaging.fakes import FakeMessenger, SentMessage
from app.core.telegram.entities import TelegramChat
from app.core.telegram.fakes import (
    InMemoryCallbackRepo,
    InMemoryTelegramChatRepo,
    InMemoryTelegramUsers,
)
from app.core.telegram.service import CallbackService, TelegramChatService
from tests.bot.builders import NOW, contact_update, location_update, text_update
from tests.unit.test_f207_addresses import InMemoryAddressRepo, InMemoryChatStates

STORE = "store-1"
ALI = 4004
ZARA = 5005


class Harness:
    def __init__(self, with_addresses: bool = True) -> None:
        self.clock = FixedClock(NOW)
        self.chats = InMemoryTelegramChatRepo()
        self.users = InMemoryUserRepo()
        self.addresses = InMemoryAddressRepo()
        self.states = InMemoryChatStates()
        self.audit = AuditService(InMemoryAuditRepo(), self.clock, AuditContext())
        self.messenger = FakeMessenger()
        scope = self.address_scope if with_addresses else None
        self.dispatcher = build_dispatcher(
            BotServices(self.chat_scope, self.messenger, addresses=scope)
        )
        self.bot = Bot("123456:TEST")

    async def webapp_url(self) -> str:
        return ""

    @asynccontextmanager
    async def chat_scope(self) -> AsyncIterator[TelegramChatService]:
        callbacks = CallbackService(InMemoryCallbackRepo(), self.clock, STORE)
        yield TelegramChatService(
            self.chats, InMemoryTelegramUsers(), callbacks, self.clock, STORE, self.webapp_url
        )

    @asynccontextmanager
    async def address_scope(self) -> AsyncIterator[AddressDraftService]:
        service = AddressService(self.addresses, self.users, self.audit, self.clock)
        yield AddressDraftService(self.states, self.users, service, self.audit, self.clock, STORE)

    def set_locale(self, locale: str, telegram_id: int = ALI) -> None:
        self.chats.rows[(STORE, telegram_id)] = TelegramChat(STORE, telegram_id, locale, NOW, NOW)

    async def feed(self, update) -> None:
        await self.dispatcher.feed_update(self.bot, update)

    async def say(self, text: str, telegram_id: int = ALI) -> SentMessage:
        await self.feed(text_update(telegram_id, text))
        return self.last()

    def last(self) -> SentMessage:
        return self.messenger.sent()[-1]


def labels(keyboard) -> list[str]:
    return [button.text for row in keyboard.rows for button in row]


@pytest.fixture
def harness() -> Harness:
    h = Harness()
    h.set_locale("uz")
    return h


def test_texts_have_the_same_keys_in_both_languages():
    assert set(CATALOGUES["uz"]) == set(CATALOGUES["ru"])
    assert all(value.strip() for catalogue in CATALOGUES.values() for value in catalogue.values())


async def test_main_menu_offers_location_request_and_saved_addresses(harness):
    await harness.say("/start")
    keyboard = harness.last().keyboard
    buttons = [b for row in keyboard.rows for b in row]
    send = next(b for b in buttons if b.text == "Manzil yuborish")
    assert send.request_location
    assert "Manzillarim" in labels(keyboard)


async def test_location_landmark_and_typed_phone_save_the_first_address_as_default(harness):
    await harness.feed(location_update(ALI, 40.7821, 72.3442))
    asked = harness.last()
    assert asked.text == CATALOGUES["uz"]["address_ask_landmark"]
    assert labels(asked.keyboard) == ["Bekor qilish"]
    asked = await harness.say("Eski bozor yonida, ko'k darvoza")
    assert asked.text == CATALOGUES["uz"]["address_ask_phone"]
    phone_button = asked.keyboard.rows[0][0]
    assert phone_button.text == "Raqamni yuborish"
    assert phone_button.request_contact
    done = await harness.say("90 765 43 21")
    assert done.text == "Manzil saqlandi: Eski bozor yonida, ko'k darvoza."
    assert "Manzil yuborish" in labels(done.keyboard)
    customer = await harness.users.get_customer_by_telegram_id(STORE, ALI)
    saved = list(harness.addresses.rows.values())
    assert [(a.user_id, a.phone, a.is_default) for a in saved] == [
        (customer.id, "+998907654321", True)
    ]
    assert harness.states.states[ALI] is None


async def test_own_shared_contact_finishes_the_address_in_russian(harness):
    harness.set_locale("ru")
    await harness.feed(location_update(ALI))
    await harness.say("Возле школы")
    await harness.feed(contact_update(ALI, "+998901112233", owner_id=ALI))
    assert harness.last().text == "Адрес сохранён: Возле школы."
    assert [a.phone for a in harness.addresses.rows.values()] == ["+998901112233"]


async def test_someone_elses_contact_is_refused_and_nothing_is_saved(harness):
    await harness.feed(location_update(ALI))
    await harness.say("Eski bozor yonida")
    await harness.feed(contact_update(ALI, "+998901112233", owner_id=ZARA))
    assert harness.last().text == CATALOGUES["uz"]["address_contact_not_own"]
    await harness.feed(contact_update(ALI, "+998901112233", owner_id=None))
    assert harness.last().text == CATALOGUES["uz"]["address_contact_not_own"]
    assert harness.addresses.rows == {}
    assert harness.states.states[ALI]["step"] == "address_phone"


@pytest.mark.parametrize(
    ("landmark", "phone", "key"),
    [
        ("x", None, "address_landmark_invalid"),
        ("Maktab yonida", "12345", "address_phone_invalid"),
    ],
)
async def test_bad_landmark_or_phone_asks_again_and_keeps_the_draft(harness, landmark, phone, key):
    await harness.feed(location_update(ALI))
    reply = await harness.say(landmark)
    if phone is not None:
        reply = await harness.say(phone)
    assert reply.text == CATALOGUES["uz"][key]
    assert "Bekor qilish" in labels(reply.keyboard)
    assert harness.addresses.rows == {}
    assert harness.states.states[ALI] is not None


async def test_cancel_clears_the_draft_and_later_text_is_unknown(harness):
    await harness.feed(location_update(ALI))
    reply = await harness.say("Bekor qilish")
    assert reply.text == CATALOGUES["uz"]["address_cancelled"]
    assert harness.states.states[ALI] is None
    reply = await harness.say("Maktab yonida")
    assert reply.text == CATALOGUES["uz"]["unknown"]
    assert harness.addresses.rows == {}


async def test_unknown_text_handler_does_not_swallow_the_landmark(harness):
    assert (await harness.say("salom")).text == CATALOGUES["uz"]["unknown"]
    await harness.feed(location_update(ALI))
    assert (await harness.say("salom")).text == CATALOGUES["uz"]["address_ask_phone"]


async def test_menu_buttons_still_work_while_a_draft_is_open(harness):
    await harness.feed(location_update(ALI))
    reply = await harness.say("Yordam")
    assert reply.text == CATALOGUES["uz"]["help_shop_soon"]
    assert harness.states.states[ALI]["step"] == "address_landmark"


async def test_draft_older_than_thirty_minutes_gets_the_expired_message(harness):
    await harness.feed(location_update(ALI))
    harness.clock.advance(timedelta(minutes=31))
    reply = await harness.say("Maktab yonida")
    assert reply.text == CATALOGUES["uz"]["address_expired"]
    assert harness.states.states[ALI] is None
    assert harness.addresses.rows == {}


async def test_contact_without_a_draft_asks_for_location_first(harness):
    await harness.feed(contact_update(ALI, "+998901112233", owner_id=ALI))
    assert harness.last().text == CATALOGUES["uz"]["address_share_location_first"]
    assert harness.addresses.rows == {}


async def test_saved_addresses_list_marks_the_default(harness):
    assert (await harness.say("Manzillarim")).text == CATALOGUES["uz"]["address_list_empty"]
    for landmark in ("Eski bozor yonida", "Maktab yonida"):
        await harness.feed(location_update(ALI))
        await harness.say(landmark)
        await harness.say("+998907654321")
    listing = (await harness.say("Manzillarim")).text
    assert listing.splitlines() == [
        "Saqlangan manzillaringiz:",
        "1. Eski bozor yonida — +998907654321 (asosiy)",
        "2. Maktab yonida — +998907654321",
    ]


async def test_group_chats_are_ignored(harness):
    await harness.feed(location_update(ALI, chat_type="group"))
    assert harness.messenger.sent() == []
    assert harness.states.states == {}


async def test_without_the_address_service_the_bot_says_unavailable():
    harness = Harness(with_addresses=False)
    harness.set_locale("ru")
    await harness.feed(location_update(ALI))
    assert harness.last().text == CATALOGUES["ru"]["address_unavailable"]
    assert (await harness.say("Мои адреса")).text == CATALOGUES["ru"]["address_unavailable"]


async def open_phone_step(harness: Harness, telegram_id: int = ALI) -> None:
    await harness.feed(location_update(telegram_id))
    await harness.say("Eski bozor yonida", telegram_id)


async def test_bot_customer_name_is_cut_to_the_users_column_size():
    harness = Harness()
    await open_phone_step(harness)
    async with harness.address_scope() as drafts:
        await drafts.finish(ALI, "+998901112233", full_name="A" * 129)
    (customer,) = harness.users.rows.values()
    assert customer.full_name == "A" * FULL_NAME_MAX
    assert FULL_NAME_MAX == 100


class RacingUserRepo(InMemoryUserRepo):
    def __init__(self) -> None:
        super().__init__()
        self.raced = False

    async def add(self, user: User) -> None:
        if not self.raced:
            self.raced = True
            await super().add(new_telegram_customer(STORE, ALI, "Ali", "uz", NOW))
            raise TelegramAccountTaken()
        await super().add(user)


async def test_mini_app_signup_racing_the_bot_still_saves_the_address_on_that_customer():
    harness = Harness()
    harness.users = RacingUserRepo()
    await open_phone_step(harness)
    reply = await harness.say("+998901112233")
    assert reply.text == CATALOGUES["uz"]["address_saved"].format(landmark="Eski bozor yonida")
    (customer,) = harness.users.rows.values()
    (address,) = harness.addresses.rows.values()
    assert address.user_id == customer.id
    assert harness.states.states[ALI] is None


async def test_inactive_customer_gets_a_translated_reply_and_the_draft_is_cleared():
    harness = Harness()
    harness.set_locale("ru")
    blocked = replace(new_telegram_customer(STORE, ALI, "Ali", "ru", NOW), active=False)
    await harness.users.add(blocked)
    await open_phone_step(harness)
    reply = await harness.say("+998901112233")
    assert reply.text == CATALOGUES["ru"]["address_account_inactive"]
    assert harness.states.states[ALI] is None
    assert harness.addresses.rows == {}


async def test_unexpected_failure_gets_a_generic_translated_reply_instead_of_silence():
    harness = Harness()
    harness.set_locale("ru")

    @asynccontextmanager
    async def broken() -> AsyncIterator[AddressDraftService]:
        raise RuntimeError("database down")
        yield

    harness.dispatcher = build_dispatcher(
        BotServices(harness.chat_scope, harness.messenger, addresses=broken)
    )
    await harness.feed(location_update(ALI))
    assert harness.last().text == CATALOGUES["ru"]["error_generic"]


async def test_foreign_contact_without_a_draft_gets_a_plain_reply_without_the_phone_keyboard(
    harness,
):
    await harness.feed(contact_update(ALI, "+998901112233", owner_id=ZARA))
    reply = harness.last()
    assert reply.text == CATALOGUES["uz"]["address_contact_not_own"]
    assert reply.keyboard is None


async def test_cancel_without_an_open_draft_shows_the_menu(harness):
    reply = await harness.say("Bekor qilish")
    assert reply.text == CATALOGUES["uz"]["welcome"]
    assert "Manzillarim" in labels(reply.keyboard)


async def test_draft_service_refuses_a_contact_that_is_not_the_senders_own(harness):
    await open_phone_step(harness)
    async with harness.address_scope() as drafts:
        with pytest.raises(AddressContactNotOwn):
            await drafts.finish(ALI, "+998901112233", contact=True, contact_owner_id=ZARA)
        with pytest.raises(AddressContactNotOwn):
            await drafts.finish(ALI, "+998901112233", contact=True, contact_owner_id=None)
    assert harness.addresses.rows == {}
