from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta

import pytest
from aiogram import Bot

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.accounts.entities import Role, User
from app.core.accounts.fakes import InMemoryTelegramLinkCodeRepo, InMemoryUserRepo
from app.core.accounts.telegram_link import TelegramLinkService
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.messaging.fakes import FakeMessenger
from app.core.telegram.entities import TelegramChat
from app.core.telegram.fakes import (
    InMemoryCallbackRepo,
    InMemoryTelegramChatRepo,
    InMemoryTelegramUsers,
)
from app.core.telegram.service import CallbackService, TelegramChatService
from app.infra.auth.throttle import InMemoryLoginThrottle
from tests.bot.builders import NOW, text_update

STORE = "store-1"
SAM = 3003


class Harness:
    def __init__(self, staff_locale: str = "ru") -> None:
        self.clock = FixedClock(NOW)
        self.chats = InMemoryTelegramChatRepo()
        self.users = InMemoryUserRepo()
        self.codes = InMemoryTelegramLinkCodeRepo()
        self.throttle = InMemoryLoginThrottle()
        self.messenger = FakeMessenger()
        self.staff = User("u-sam", STORE, "sam", "x", (Role.COURIER,), locale=staff_locale)
        self.users.rows[self.staff.id] = self.staff
        self.dispatcher = build_dispatcher(
            BotServices(self.chat_scope, self.messenger, self.link_scope)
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

    def link_service(self) -> TelegramLinkService:
        return TelegramLinkService(
            users=self.users,
            codes=self.codes,
            chats=self.chats,
            throttle=self.throttle,
            audit=AuditService(InMemoryAuditRepo(), self.clock),
            clock=self.clock,
        )

    @asynccontextmanager
    async def link_scope(self) -> AsyncIterator[TelegramLinkService]:
        yield self.link_service()

    async def code(self) -> str:
        return (await self.link_service().issue_code(self.staff.id)).code

    async def feed(self, text: str, chat_type: str = "private") -> None:
        await self.dispatcher.feed_update(self.bot, text_update(SAM, text, chat_type=chat_type))

    def set_chat_locale(self, locale: str) -> None:
        self.chats.rows[(STORE, SAM)] = TelegramChat(STORE, SAM, locale, NOW, NOW)

    def texts(self) -> list[str]:
        return [m.text for m in self.messenger.sent()]


@pytest.fixture
def harness() -> Harness:
    return Harness()


def done_text(locale: str) -> str:
    return CATALOGUES[locale]["link_done"].format(username="sam")


async def test_link_command_links_staff_and_names_username_in_user_locale(harness) -> None:
    harness.set_chat_locale("uz")
    code = await harness.code()
    await harness.feed(f"/link {code}")
    assert harness.users.rows["u-sam"].telegram_id == SAM
    sent = harness.messenger.sent()[-1]
    assert sent.text == done_text("ru")
    assert "sam" in sent.text
    assert sent.keyboard is not None
    assert harness.chats.rows[(STORE, SAM)].locale == "ru"


async def test_start_deep_link_from_new_chat_links_then_shows_menu_in_user_locale(
    harness,
) -> None:
    code = await harness.code()
    await harness.feed(f"/start link_{code}")
    assert harness.users.rows["u-sam"].telegram_id == SAM
    assert harness.texts() == [done_text("ru")]
    labels = [b.text for row in harness.messenger.sent()[-1].keyboard.rows for b in row]
    assert CATALOGUES["ru"]["menu_help"] in labels
    assert CATALOGUES["uz"]["choose_language"] not in harness.texts()
    await harness.feed("/help")
    assert harness.texts()[-1] == CATALOGUES["ru"]["help_shop_soon"]


@pytest.mark.parametrize(
    ("chat_locale", "make_text", "key"),
    [
        ("uz", lambda code: "/link ZZZZZZZZ", "link_invalid"),
        ("ru", lambda code: "/link ZZZZZZZZ", "link_invalid"),
        ("ru", lambda code: "/link abc", "link_invalid"),
        ("uz", lambda code: f"/link {code}", "link_expired"),
        ("ru", lambda code: f"/start link_{code}", "link_expired"),
    ],
)
async def test_bad_codes_reply_in_chat_locale_and_never_echo_code(
    harness, chat_locale, make_text, key
) -> None:
    harness.set_chat_locale(chat_locale)
    code = await harness.code()
    if key == "link_expired":
        harness.clock.advance(timedelta(minutes=11))
    text = make_text(code)
    await harness.feed(text)
    assert harness.users.rows["u-sam"].telegram_id is None
    assert CATALOGUES[chat_locale][key] in harness.texts()
    for sent in harness.texts():
        assert code not in sent
        assert "ZZZZZZZZ" not in sent


async def test_used_code_is_refused_the_second_time(harness) -> None:
    harness.set_chat_locale("uz")
    code = await harness.code()
    await harness.feed(f"/link {code}")
    harness.users.rows["u-sam"] = replace(harness.users.rows["u-sam"], telegram_id=None)
    await harness.feed(f"/link {code}")
    assert harness.texts()[-1] == CATALOGUES["ru"]["link_invalid"]


async def test_too_many_wrong_codes_are_throttled(harness) -> None:
    harness.set_chat_locale("uz")
    for _ in range(5):
        await harness.feed("/link ZZZZZZZZ")
    code = await harness.code()
    await harness.feed(f"/link {code}")
    assert harness.texts()[-1] == CATALOGUES["uz"]["link_throttled"]
    assert harness.users.rows["u-sam"].telegram_id is None


@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_link_without_code_explains_usage(harness, locale) -> None:
    harness.set_chat_locale(locale)
    await harness.feed("/link")
    assert harness.texts() == [CATALOGUES[locale]["link_usage"]]


async def test_link_in_group_chat_is_ignored(harness) -> None:
    code = await harness.code()
    await harness.feed(f"/link {code}", chat_type="group")
    await harness.feed(f"/start link_{code}", chat_type="group")
    assert harness.messenger.outbox == []
    assert harness.users.rows["u-sam"].telegram_id is None


async def test_link_without_wired_service_says_unavailable() -> None:
    harness = Harness()
    harness.dispatcher = build_dispatcher(BotServices(harness.chat_scope, harness.messenger))
    harness.set_chat_locale("uz")
    await harness.feed("/link ABCD2345")
    assert harness.texts() == [CATALOGUES["uz"]["link_unavailable"]]


async def test_plain_start_still_shows_picker_for_new_chat(harness) -> None:
    await harness.feed("/start")
    assert harness.texts() == [CATALOGUES["uz"]["choose_language"]]


def test_link_texts_exist_in_both_languages_and_hide_the_code() -> None:
    keys = {"link_done", "link_invalid", "link_expired", "link_throttled", "link_usage"}
    for locale in ("uz", "ru"):
        assert keys <= CATALOGUES[locale].keys()
        assert "{code}" not in "".join(CATALOGUES[locale][k] for k in keys)
