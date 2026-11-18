import asyncio
import logging

import pytest

from app.core.messaging.fakes import FakeMessenger
from app.core.messaging.ports import Button, Keyboard
from app.infra import bot as bot_runner
from app.infra.messaging import build_messenger
from app.infra.telegram.messenger import TelegramMessenger


class RecordingBot:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    async def send_message(self, *args, **kwargs) -> None:
        self.calls.append(("send_message", args, kwargs))

    async def edit_message_text(self, *args, **kwargs) -> None:
        self.calls.append(("edit_message_text", args, kwargs))

    async def answer_callback_query(self, *args, **kwargs) -> None:
        self.calls.append(("answer_callback_query", args, kwargs))


@pytest.mark.parametrize(
    ("token", "polls"),
    [("", False), ("  ", False), ("123456:ABCdef", True), ("not-a-token", False)],
)
def test_runner_polls_only_with_a_token(token: str, polls: bool) -> None:
    assert bot_runner.should_poll(token) is polls


async def test_runner_idles_without_token(monkeypatch, caplog) -> None:
    monkeypatch.setattr(bot_runner, "raw_bot_token", lambda: "")
    stop = asyncio.Event()
    stop.set()
    with caplog.at_level(logging.INFO, logger="app.bot"):
        await bot_runner.run_bot("postgresql+asyncpg://unused/none", stop)
    assert bot_runner.IDLE_LINE in caplog.text


def test_fake_messenger_is_used_without_token() -> None:
    assert isinstance(build_messenger(""), FakeMessenger)
    assert isinstance(build_messenger("change-me"), FakeMessenger)
    assert isinstance(build_messenger("123456:TEST"), TelegramMessenger)


async def test_telegram_messenger_sends_plain_text_with_mini_app_button() -> None:
    bot = RecordingBot()
    messenger = TelegramMessenger(bot)
    keyboard = Keyboard(((Button("Shop", webapp_url="https://shop.example"),),))
    await messenger.send(7, "Salom", keyboard)
    name, args, kwargs = bot.calls[0]
    assert (name, args) == ("send_message", (7, "Salom"))
    assert kwargs["parse_mode"] is None
    assert kwargs["reply_markup"].keyboard[0][0].web_app.url == "https://shop.example"


async def test_telegram_messenger_inline_callbacks_edit_and_answer() -> None:
    bot = RecordingBot()
    messenger = TelegramMessenger(bot)
    inline = Keyboard(((Button("Ru", callback="lang:abc"),),), inline=True)
    await messenger.send(7, "Til", inline)
    await messenger.edit(7, 9, "Ok")
    await messenger.answer_callback("cb1", "Done")
    assert bot.calls[0][2]["reply_markup"].inline_keyboard[0][0].callback_data == "lang:abc"
    assert bot.calls[1][2]["message_id"] == 9
    assert bot.calls[2] == ("answer_callback_query", ("cb1",), {"text": "Done"})
