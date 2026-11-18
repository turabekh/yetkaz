from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from aiogram import Bot

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.clock import FixedClock
from app.core.messaging.fakes import CallbackAnswer, EditedMessage, FakeMessenger, SentMessage
from app.core.telegram.entities import LinkedUser
from app.core.telegram.fakes import (
    InMemoryCallbackRepo,
    InMemoryTelegramChatRepo,
    InMemoryTelegramUsers,
)
from app.core.telegram.service import CallbackService, TelegramChatService
from tests.bot.builders import NOW, callback_update, text_update, voice_update

STORE = "store-1"
ALI = 1001


class Harness:
    def __init__(self, webapp_url: str = "") -> None:
        self.clock = FixedClock(NOW)
        self.chats = InMemoryTelegramChatRepo()
        self.users = InMemoryTelegramUsers()
        self.callbacks = InMemoryCallbackRepo()
        self.messenger = FakeMessenger()
        self.webapp_url = webapp_url
        self.dispatcher = build_dispatcher(BotServices(self.scope, self.messenger))
        self.bot = Bot("123456:TEST")

    async def current_url(self) -> str:
        return self.webapp_url

    @asynccontextmanager
    async def scope(self) -> AsyncIterator[TelegramChatService]:
        callbacks = CallbackService(self.callbacks, self.clock, STORE)
        yield TelegramChatService(
            self.chats, self.users, callbacks, self.clock, STORE, self.current_url
        )

    async def feed(self, update) -> None:
        await self.dispatcher.feed_update(self.bot, update)

    def last_sent(self) -> SentMessage:
        return self.messenger.sent()[-1]

    def callback_for(self, locale: str) -> str:
        picker = next(
            m for m in reversed(self.messenger.sent()) if m.keyboard and m.keyboard.inline
        )
        labels = {"uz": CATALOGUES["uz"]["language_name"], "ru": CATALOGUES["ru"]["language_name"]}
        button = next(row[0] for row in picker.keyboard.rows if row[0].text == labels[locale])
        return button.callback


def button_texts(message: SentMessage) -> list[str]:
    return [button.text for row in message.keyboard.rows for button in row]


@pytest.fixture
def harness() -> Harness:
    return Harness()


async def test_first_start_shows_language_picker_uz_first(harness: Harness) -> None:
    await harness.feed(text_update(ALI, "/start"))
    sent = harness.last_sent()
    assert sent.chat_id == ALI
    assert sent.text == CATALOGUES["uz"]["choose_language"]
    assert sent.keyboard.inline
    assert button_texts(sent) == [
        CATALOGUES["uz"]["language_name"],
        CATALOGUES["ru"]["language_name"],
    ]
    assert all(len(row[0].callback.encode()) <= 64 for row in sent.keyboard.rows)
    assert harness.chats.rows[(STORE, ALI)].locale is None


async def test_choosing_russian_stores_locale_and_shows_russian_menu(harness: Harness) -> None:
    await harness.feed(text_update(ALI, "/start"))
    await harness.feed(callback_update(ALI, harness.callback_for("ru")))
    assert harness.chats.rows[(STORE, ALI)].locale == "ru"
    assert any(isinstance(m, CallbackAnswer) and m.text is None for m in harness.messenger.outbox)
    assert any(
        isinstance(m, EditedMessage) and m.text == CATALOGUES["ru"]["language_set"]
        for m in harness.messenger.outbox
    )
    menu = harness.last_sent()
    assert menu.text == CATALOGUES["ru"]["welcome"]
    assert "Мои заказы" in button_texts(menu)


async def test_second_start_remembers_language(harness: Harness) -> None:
    await harness.feed(text_update(ALI, "/start"))
    await harness.feed(callback_update(ALI, harness.callback_for("ru")))
    await harness.feed(text_update(ALI, "/start"))
    assert harness.last_sent().text == CATALOGUES["ru"]["welcome"]
    assert not harness.last_sent().keyboard.inline


async def test_language_switch_from_menu_reopens_picker(harness: Harness) -> None:
    await harness.feed(text_update(ALI, "/start"))
    await harness.feed(callback_update(ALI, harness.callback_for("ru")))
    await harness.feed(text_update(ALI, CATALOGUES["ru"]["menu_language"]))
    assert harness.last_sent().keyboard.inline
    await harness.feed(callback_update(ALI, harness.callback_for("uz")))
    assert harness.chats.rows[(STORE, ALI)].locale == "uz"
    assert harness.last_sent().text == CATALOGUES["uz"]["welcome"]


async def test_double_tap_on_language_answers_already_done_and_changes_nothing(
    harness: Harness,
) -> None:
    await harness.feed(text_update(ALI, "/start"))
    data = harness.callback_for("ru")
    other = harness.callback_for("uz")
    await harness.feed(callback_update(ALI, data))
    sent_before = len(harness.messenger.sent())
    await harness.feed(callback_update(ALI, data))
    assert harness.messenger.outbox[-1] == CallbackAnswer(
        harness.messenger.outbox[-1].callback_id, CATALOGUES["ru"]["already_done"]
    )
    assert len(harness.messenger.sent()) == sent_before
    assert harness.chats.rows[(STORE, ALI)].locale == "ru"
    await harness.feed(callback_update(ALI, other))
    assert harness.chats.rows[(STORE, ALI)].locale == "uz"


async def test_expired_callback_changes_nothing(harness: Harness) -> None:
    await harness.feed(text_update(ALI, "/start"))
    data = harness.callback_for("ru")
    harness.clock.advance(timedelta(hours=25))
    await harness.feed(callback_update(ALI, data))
    assert harness.messenger.outbox[-1].text == CATALOGUES["uz"]["expired"]
    assert harness.chats.rows[(STORE, ALI)].locale is None


async def test_unknown_callback_is_expired(harness: Harness) -> None:
    await harness.feed(callback_update(ALI, "lang:nope"))
    assert harness.messenger.outbox[-1].text == CATALOGUES["uz"]["expired"]


async def test_unknown_text_gets_short_help_not_an_order(harness: Harness) -> None:
    await harness.feed(text_update(ALI, "2 kilo kartoshka"))
    assert harness.last_sent().text == CATALOGUES["uz"]["unknown"]


async def test_voice_gets_placeholder(harness: Harness) -> None:
    await harness.feed(voice_update(ALI))
    assert harness.last_sent().text == CATALOGUES["uz"]["voice_soon"]


async def test_orders_and_help_buttons(harness: Harness) -> None:
    await harness.feed(text_update(ALI, CATALOGUES["uz"]["menu_orders"]))
    assert harness.last_sent().text == CATALOGUES["uz"]["orders_soon"]
    await harness.feed(text_update(ALI, CATALOGUES["uz"]["menu_help"]))
    assert harness.last_sent().text == CATALOGUES["uz"]["help_shop_soon"]


async def test_shop_button_hidden_without_webapp_url(harness: Harness) -> None:
    await harness.feed(text_update(ALI, "/help"))
    assert CATALOGUES["uz"]["menu_shop"] not in button_texts(harness.last_sent())


async def test_shop_button_opens_mini_app_when_url_set() -> None:
    harness = Harness(webapp_url="https://shop.example/app")
    await harness.feed(text_update(ALI, "/help"))
    sent = harness.last_sent()
    assert sent.text == CATALOGUES["uz"]["help"]
    shop = sent.keyboard.rows[0][0]
    assert shop.text == CATALOGUES["uz"]["menu_shop"]
    assert shop.webapp_url == "https://shop.example/app"


async def test_linked_user_with_two_roles_gets_menu_in_user_locale(harness: Harness) -> None:
    harness.users.add(ALI, LinkedUser("user-ali", "ru", ("owner", "customer")))
    await harness.feed(text_update(ALI, "/start"))
    assert harness.last_sent().text == CATALOGUES["ru"]["welcome"]
    assert harness.chats.rows[(STORE, ALI)].user_id == "user-ali"
    await harness.feed(text_update(ALI, "/language"))
    await harness.feed(callback_update(ALI, harness.callback_for("uz")))
    assert harness.users.linked(ALI)[0].locale == "uz"
    assert harness.chats.rows[(STORE, ALI)].locale == "uz"


@pytest.mark.parametrize("key", sorted(CATALOGUES["uz"]))
def test_every_text_exists_in_both_languages(key: str) -> None:
    assert CATALOGUES["ru"][key]
