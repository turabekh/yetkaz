import asyncio
import logging
import re

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Message
from aiohttp.test_utils import TestClient, TestServer

from app.infra import bot as bot_runner
from app.infra.telegram.webhook import (
    HEALTH_PATH,
    build_webhook_app,
    webhook_path,
    webhook_secret,
)
from app.settings import PLACEHOLDER_SECRET_KEY, AppSettings
from tests.bot.builders import text_update

TOKEN = "123456789:AAFakeTokenForTestsOnly_abcdefghijk"
KEY = "k" * 40
URL = "https://shop.example.uz/telegram/webhook"
PATH = "/telegram/webhook"
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
DSN = "postgresql+asyncpg://unused/none"


class Calls:
    def __init__(self) -> None:
        self.polled: list[str] = []
        self.deleted: list[dict] = []
        self.webhooks: list[tuple[str, dict]] = []
        self.order: list[str] = []


@pytest.fixture
def calls(monkeypatch) -> Calls:
    recorded = Calls()

    async def me(self):
        return None

    async def start_polling(self, bot, **kwargs) -> None:
        recorded.order.append("poll")
        recorded.polled.append(bot.token)

    async def delete_webhook(self, **kwargs) -> bool:
        recorded.order.append("delete_webhook")
        recorded.deleted.append(kwargs)
        return True

    async def set_webhook(self, url, **kwargs) -> bool:
        recorded.webhooks.append((url, kwargs))
        return True

    monkeypatch.setattr(Bot, "me", me)
    monkeypatch.setattr(Bot, "delete_webhook", delete_webhook)
    monkeypatch.setattr(Bot, "set_webhook", set_webhook)
    monkeypatch.setattr(Dispatcher, "start_polling", start_polling)
    return recorded


def stopping_soon() -> asyncio.Event:
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.05, stop.set)
    return stop


def recording_dispatcher() -> tuple[Dispatcher, list[str]]:
    seen: list[str] = []
    dispatcher = Dispatcher()

    @dispatcher.message()
    async def record(message: Message) -> None:
        seen.append(message.text or "")

    return dispatcher, seen


async def webhook_client(dispatcher: Dispatcher, secret: str) -> TestClient:
    application = build_webhook_app(
        dispatcher, Bot(TOKEN), PATH, secret, handle_in_background=False
    )
    client = TestClient(TestServer(application))
    await client.start_server()
    return client


def update_body(text: str) -> str:
    return text_update(7, text).model_dump_json(exclude_none=True)


def test_settings_default_to_polling_on_port_8043(monkeypatch) -> None:
    monkeypatch.delenv("TELEGRAM_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_PORT", raising=False)
    settings = AppSettings()
    assert settings.telegram_webhook_url == ""
    assert settings.telegram_webhook_port == 8043
    assert bot_runner.bot_mode(settings.telegram_webhook_url) == bot_runner.POLLING


def test_settings_read_webhook_url_and_port_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_WEBHOOK_URL", URL)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_PORT", "9001")
    settings = AppSettings()
    assert settings.telegram_webhook_port == 9001
    assert bot_runner.bot_mode(settings.telegram_webhook_url) == bot_runner.WEBHOOK


def test_webhook_secret_is_stable_and_differs_per_key() -> None:
    assert webhook_secret(KEY) == webhook_secret(KEY)
    assert webhook_secret(KEY) != webhook_secret(KEY + "x")
    assert KEY not in webhook_secret(KEY)


def test_webhook_secret_fits_telegram_secret_token_rules() -> None:
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,256}", webhook_secret(KEY))
    assert len(webhook_secret(KEY)) == 64


@pytest.mark.parametrize(
    ("url", "path"),
    [
        (URL, PATH),
        ("https://shop.example.uz:8443/tg/hook", "/tg/hook"),
        ("  https://shop.example.uz/hook  ", "/hook"),
        ("http://shop.example.uz/telegram/webhook", None),
        ("https://shop.example.uz", None),
        ("https://shop.example.uz/", None),
        ("https:///telegram/webhook", None),
        ("shop.example.uz/telegram/webhook", None),
        ("https://shop.example.uz/hook?x=1", None),
        ("https://shop.example.uz/hook/{id}", None),
        (f"https://shop.example.uz{HEALTH_PATH}", None),
        ("", None),
    ],
)
def test_webhook_url_must_be_https_with_a_path(url, path) -> None:
    assert webhook_path(url) == path


async def test_webhook_handler_refuses_a_missing_secret_before_the_dispatcher() -> None:
    dispatcher, seen = recording_dispatcher()
    client = await webhook_client(dispatcher, webhook_secret(KEY))
    try:
        response = await client.post(
            PATH, data=update_body("salom"), headers={"Content-Type": "application/json"}
        )
        assert response.status == 401
        assert seen == []
    finally:
        await client.close()


async def test_webhook_handler_refuses_a_wrong_secret_before_the_dispatcher() -> None:
    dispatcher, seen = recording_dispatcher()
    client = await webhook_client(dispatcher, webhook_secret(KEY))
    try:
        for wrong in (webhook_secret(KEY + "x"), KEY, ""):
            response = await client.post(
                PATH,
                data=update_body("salom"),
                headers={"Content-Type": "application/json", SECRET_HEADER: wrong},
            )
            assert response.status == 401
        assert seen == []
    finally:
        await client.close()


async def test_webhook_handler_passes_a_valid_update_to_the_dispatcher() -> None:
    dispatcher, seen = recording_dispatcher()
    client = await webhook_client(dispatcher, webhook_secret(KEY))
    try:
        response = await client.post(
            PATH,
            data=update_body("salom"),
            headers={"Content-Type": "application/json", SECRET_HEADER: webhook_secret(KEY)},
        )
        assert response.status == 200
        assert seen == ["salom"]
    finally:
        await client.close()


async def test_webhook_health_path_answers_without_a_secret() -> None:
    dispatcher, _ = recording_dispatcher()
    client = await webhook_client(dispatcher, webhook_secret(KEY))
    try:
        response = await client.get(HEALTH_PATH)
        assert response.status == 200
        assert await response.json() == {"status": "ok"}
    finally:
        await client.close()


def test_webhook_app_refuses_an_empty_secret() -> None:
    dispatcher, _ = recording_dispatcher()
    with pytest.raises(ValueError, match="secret"):
        build_webhook_app(dispatcher, Bot(TOKEN), PATH, "")


async def test_webhook_mode_registers_the_webhook_and_never_polls(calls) -> None:
    await bot_runner.run_bot(
        DSN, stopping_soon(), token=TOKEN, webhook_url=URL, webhook_port=0, secret_key=KEY
    )
    assert calls.polled == []
    assert calls.deleted == []
    assert len(calls.webhooks) == 1
    url, kwargs = calls.webhooks[0]
    assert url == URL
    assert kwargs["secret_token"] == webhook_secret(KEY)
    assert kwargs["drop_pending_updates"] is False
    assert "message" in kwargs["allowed_updates"]
    assert "callback_query" in kwargs["allowed_updates"]


async def test_polling_mode_deletes_the_webhook_before_polling_and_keeps_pending_updates(
    calls,
) -> None:
    await bot_runner.run_bot(DSN, asyncio.Event(), token=TOKEN, secret_key=KEY)
    assert calls.order == ["delete_webhook", "poll"]
    assert calls.deleted == [{"drop_pending_updates": False}]
    assert calls.webhooks == []


@pytest.mark.parametrize(
    "url", ["http://shop.example.uz/telegram/webhook", "https://shop.example.uz"]
)
async def test_invalid_webhook_url_idles_with_a_clear_line_and_does_not_poll(
    calls, caplog, url
) -> None:
    with caplog.at_level(logging.INFO, logger="app.bot"):
        await bot_runner.run_bot(
            DSN, stopping_soon(), token=TOKEN, webhook_url=url, webhook_port=0, secret_key=KEY
        )
    assert bot_runner.WEBHOOK_URL_LINE in caplog.text
    assert calls.polled == []
    assert calls.webhooks == []
    assert calls.deleted == []


@pytest.mark.parametrize("key", ["", "short", PLACEHOLDER_SECRET_KEY])
async def test_webhook_mode_without_a_real_secret_key_refuses_to_start(calls, caplog, key) -> None:
    with caplog.at_level(logging.INFO, logger="app.bot"):
        await bot_runner.run_bot(
            DSN, stopping_soon(), token=TOKEN, webhook_url=URL, webhook_port=0, secret_key=key
        )
    assert bot_runner.WEBHOOK_SECRET_LINE in caplog.text
    assert calls.polled == []
    assert calls.webhooks == []


async def test_missing_token_still_idles_in_webhook_mode(calls, caplog) -> None:
    stop = asyncio.Event()
    stop.set()
    with caplog.at_level(logging.INFO, logger="app.bot"):
        await bot_runner.run_bot(DSN, stop, token="", webhook_url=URL, secret_key=KEY)
    assert bot_runner.IDLE_LINE in caplog.text
    assert calls.webhooks == []


async def test_polling_continues_when_deleting_the_webhook_hits_a_network_error(
    calls, monkeypatch, caplog
) -> None:
    async def delete_webhook(self, **kwargs) -> bool:
        raise OSError("offline")

    monkeypatch.setattr(Bot, "delete_webhook", delete_webhook)
    with caplog.at_level(logging.WARNING, logger="app.bot"):
        await bot_runner.run_bot(DSN, asyncio.Event(), token=TOKEN)
    assert calls.polled == [TOKEN]
    assert TOKEN not in caplog.text
