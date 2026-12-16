import asyncio
import logging
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
from aiogram.methods import GetMe

from app.bot.dispatcher import build_dispatcher
from app.bot.keyboards import main_menu
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.clock import FixedClock
from app.core.dev.entities import DatabaseHealth
from app.core.dev.service import DevService
from app.core.settings.errors import InvalidType
from app.core.settings.fakes import FakeEnvironment
from app.core.settings.registry import REGISTRY
from app.core.settings.service import coerce
from app.core.telegram.entities import LinkedUser, StoredCallback
from app.core.telegram.fakes import InMemoryCallbackRepo
from app.core.telegram.service import CallbackService
from app.infra import bot as bot_runner
from app.infra.kit.files import RepoKitFiles
from app.infra.log_redaction import TokenRedactionFilter, install_token_redaction
from app.infra.messaging import token_state
from app.main import create_app
from tests.bot.builders import NOW, callback_update, text_update
from tests.bot.test_f202_bot_skeleton import ALI, STORE, Harness

TOKEN = "123456789:AAFakeTokenForTestsOnly_abcdefghijk"
WEBAPP = REGISTRY["telegram.webapp_url"]


class FailingEditMessenger:
    def __init__(self, inner) -> None:
        self.inner = inner

    async def send(self, *args, **kwargs) -> None:
        await self.inner.send(*args, **kwargs)

    async def edit(self, *args, **kwargs) -> None:
        raise RuntimeError("message is too old to edit")

    async def answer_callback(self, *args, **kwargs) -> None:
        await self.inner.answer_callback(*args, **kwargs)


class FakeProbe:
    async def database(self) -> DatabaseHealth:
        return DatabaseHealth(True, 1.0)

    async def queue_depth(self) -> int | None:
        return None

    async def worker(self):
        return None


@pytest.mark.parametrize(
    ("raw", "state"),
    [("", "missing"), ("   ", "missing"), ("change-me", "malformed"), (TOKEN, "usable")],
)
def test_token_state_classifies_without_revealing_the_value(raw: str, state: str) -> None:
    assert token_state(raw) == state


@pytest.mark.parametrize(
    ("raw", "state"), [("", "missing"), ("change-me", "malformed"), (TOKEN, "usable")]
)
async def test_dev_health_reports_bot_token_state_and_never_the_value(
    tmp_path: Path, raw: str, state: str
) -> None:
    service = DevService(
        RepoKitFiles(str(tmp_path)),
        FixedClock(),
        FakeEnvironment({"TELEGRAM_BOT_TOKEN": raw}),
        adapters={"messenger": "FakeMessenger"},
        secret_states={"telegram.bot_token": token_state},
    )
    health = await service.health(FakeProbe(), "dev")
    bot_secret = next(s for s in health.secrets if s.env_var == "TELEGRAM_BOT_TOKEN")
    assert bot_secret.state == state
    assert ("messenger", "FakeMessenger") in [(a.port, a.adapter) for a in health.adapters]
    if raw:
        assert raw not in repr(health)


def test_api_health_lists_the_messenger_adapter() -> None:
    app = create_app()
    assert app.state.dev_service.adapters["messenger"] == type(app.state.messengers).__name__


@pytest.mark.parametrize(
    ("raw", "line"),
    [("", bot_runner.IDLE_LINE), ("change-me", bot_runner.MALFORMED_LINE)],
)
async def test_bot_idles_with_distinct_lines(raw: str, line: str, caplog) -> None:
    stop = asyncio.Event()
    stop.set()
    with caplog.at_level(logging.INFO, logger="app.bot"):
        await bot_runner.run_bot("postgresql+asyncpg://unused/none", stop, token=raw)
    assert line in caplog.text
    assert bot_runner.IDLE_LINE != bot_runner.MALFORMED_LINE


async def test_valid_token_reaches_polling_after_network_retries(monkeypatch) -> None:
    attempts: list[int] = []
    polled: list[str] = []
    delays: list[float] = []

    async def me(self):
        attempts.append(1)
        if len(attempts) < 3:
            raise TelegramNetworkError(GetMe(), "offline")
        return None

    async def start_polling(self, bot, **kwargs) -> None:
        polled.append(bot.token)

    async def sleep(delay: float) -> None:
        delays.append(delay)

    async def delete_webhook(self, **kwargs) -> bool:
        return True

    monkeypatch.setattr(Bot, "me", me)
    monkeypatch.setattr(Bot, "delete_webhook", delete_webhook)
    monkeypatch.setattr(Dispatcher, "start_polling", start_polling)
    await bot_runner.run_bot(
        "postgresql+asyncpg://unused/none", asyncio.Event(), token=TOKEN, sleep=sleep
    )
    assert polled == [TOKEN]
    assert delays == [1.0, 2.0]


async def test_rejected_token_idles_without_polling(monkeypatch, caplog) -> None:
    polled: list[str] = []

    async def me(self):
        raise TelegramUnauthorizedError(GetMe(), "Unauthorized")

    async def start_polling(self, bot, **kwargs) -> None:
        polled.append(bot.token)

    monkeypatch.setattr(Bot, "me", me)
    monkeypatch.setattr(Dispatcher, "start_polling", start_polling)
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.01, stop.set)
    with caplog.at_level(logging.INFO, logger="app.bot"):
        await bot_runner.run_bot("postgresql+asyncpg://unused/none", stop, token=TOKEN)
    assert polled == []
    assert caplog.text.count(bot_runner.REJECTED_LINE) == 1


@pytest.mark.parametrize(
    ("raw", "ok"),
    [
        ("", True),
        ("https://shop.example.uz", True),
        ("https://shop.example.uz/app?x=1", True),
        ("http://shop.example.uz", False),
        ("shop.example.uz", False),
        ("https://", False),
        ("javascript:alert(1)", False),
        ("https://shop example.uz", False),
    ],
)
def test_webapp_url_setting_accepts_only_absolute_https(raw: str, ok: bool) -> None:
    if ok:
        assert coerce(WEBAPP, raw) == raw
    else:
        with pytest.raises(InvalidType):
            coerce(WEBAPP, raw)


@pytest.mark.parametrize(
    ("url", "shown"),
    [("https://shop.example.uz", True), ("http://shop.example.uz", False), ("", False)],
)
def test_main_menu_shows_shop_button_only_for_https(url: str, shown: bool) -> None:
    keyboard = main_menu("uz", url)
    assert any(b.webapp_url for row in keyboard.rows for b in row) is shown


async def test_group_messages_and_callbacks_are_ignored() -> None:
    harness = Harness()
    await harness.feed(text_update(ALI, "/start", chat_type="group"))
    assert harness.messenger.outbox == []
    assert harness.chats.rows == {}


async def test_menu_still_sent_when_editing_the_picker_fails() -> None:
    harness = Harness()
    inner = harness.messenger
    harness.dispatcher = build_dispatcher(BotServices(harness.scope, FailingEditMessenger(inner)))
    await harness.feed(text_update(ALI, "/start"))
    await harness.feed(callback_update(ALI, harness.callback_for("ru")))
    assert harness.last_sent().text == CATALOGUES["ru"]["welcome"]


async def test_unlinked_chat_clears_user_id_and_locale_syncs_to_every_linked_user() -> None:
    harness = Harness()
    harness.users.add(ALI, LinkedUser("user-a", "ru", ("owner",)))
    harness.users.add(ALI, LinkedUser("user-b", "ru", ("customer",)))
    await harness.feed(text_update(ALI, "/language"))
    await harness.feed(callback_update(ALI, harness.callback_for("uz")))
    assert [u.locale for u in harness.users.linked(ALI)] == ["uz", "uz"]
    harness.users.unlink(ALI)
    await harness.feed(text_update(ALI, "/start"))
    assert harness.chats.rows[(STORE, ALI)].user_id is None


async def test_issuing_a_callback_prunes_expired_ones() -> None:
    repo = InMemoryCallbackRepo()
    clock = FixedClock(NOW)
    old = StoredCallback("old", STORE, "lang", {}, NOW - timedelta(minutes=1))
    other_store = StoredCallback("other", "store-2", "lang", {}, NOW - timedelta(minutes=1))
    fresh = StoredCallback("fresh", STORE, "lang", {}, NOW + timedelta(hours=1))
    for row in (old, other_store, fresh):
        await repo.add(row)
    await CallbackService(repo, clock, STORE).issue("lang", {"locale": "uz"})
    assert "old" not in repo.rows
    assert {"other", "fresh"} <= set(repo.rows)


def test_log_filter_redacts_token_in_messages_and_tracebacks() -> None:
    redaction = TokenRedactionFilter((TOKEN,))
    try:
        raise RuntimeError(f"failed https://api.telegram.org/bot{TOKEN}/getMe")
    except RuntimeError:
        record = logging.LogRecord("app.bot", logging.ERROR, __file__, 1, "x %s", (TOKEN,), None)
        record.exc_info = sys.exc_info()
    redaction.filter(record)
    rendered = logging.Formatter().format(record)
    assert TOKEN not in rendered
    assert "bot[redacted]" in rendered


def test_log_filter_redacts_unknown_bot_urls() -> None:
    redaction = TokenRedactionFilter(())
    record = logging.LogRecord(
        "aiogram", logging.ERROR, __file__, 1, f"GET /bot{TOKEN}/getUpdates", None, None
    )
    redaction.filter(record)
    assert TOKEN not in record.getMessage()


def test_text_catalogues_have_the_same_keys_both_ways() -> None:
    uz, ru = set(CATALOGUES["uz"]), set(CATALOGUES["ru"])
    assert uz - ru == set()
    assert ru - uz == set()
    assert all(CATALOGUES[locale][key].strip() for locale in ("uz", "ru") for key in uz)


def test_redaction_covers_child_loggers_when_root_had_no_handlers(monkeypatch, capsys):
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    token = "123456789:" + "A" * 35
    install_token_redaction((token,), ("",))
    logging.getLogger("aiogram.test").warning("calling https://api.telegram.org/bot%s/getMe", token)
    for handler in root.handlers:
        handler.flush()
    err = capsys.readouterr().err
    assert token not in err
    assert "bot[redacted]" in err
