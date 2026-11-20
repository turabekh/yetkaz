import io
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from app.core.messaging.ports import (
    Button,
    FileTooLarge,
    FileUnavailable,
    Keyboard,
    MessageRejected,
    RecipientUnreachable,
)


class LimitedBuffer(io.BytesIO):
    def __init__(self, max_bytes: int | None) -> None:
        super().__init__()
        self.max_bytes = max_bytes

    def write(self, data: Any) -> int:
        if self.max_bytes is not None and self.tell() + len(data) > self.max_bytes:
            raise FileTooLarge("telegram file too big")
        return super().write(data)


def inline_button(button: Button) -> InlineKeyboardButton:
    if button.webapp_url:
        return InlineKeyboardButton(text=button.text, web_app=WebAppInfo(url=button.webapp_url))
    return InlineKeyboardButton(text=button.text, callback_data=button.callback)


def reply_button(button: Button) -> KeyboardButton:
    web_app = WebAppInfo(url=button.webapp_url) if button.webapp_url else None
    return KeyboardButton(
        text=button.text,
        web_app=web_app,
        request_location=button.request_location or None,
        request_contact=button.request_contact or None,
    )


def markup(keyboard: Keyboard | None) -> Any:
    if keyboard is None:
        return None
    if keyboard.inline:
        return InlineKeyboardMarkup(
            inline_keyboard=[[inline_button(b) for b in row] for row in keyboard.rows]
        )
    return ReplyKeyboardMarkup(
        keyboard=[[reply_button(b) for b in row] for row in keyboard.rows], resize_keyboard=True
    )


@contextmanager
def mapped_errors() -> Iterator[None]:
    try:
        yield
    except TelegramForbiddenError as failure:
        raise RecipientUnreachable(str(failure)) from failure
    except TelegramBadRequest as failure:
        if "chat not found" in str(failure).lower():
            raise RecipientUnreachable(str(failure)) from failure
        raise MessageRejected(str(failure)) from failure


class TelegramMessenger:
    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def send(self, chat_id: int, text: str, keyboard: Keyboard | None = None) -> int | None:
        with mapped_errors():
            sent = await self.bot.send_message(
                chat_id, text, reply_markup=markup(keyboard), parse_mode=None
            )
        return getattr(sent, "message_id", None)

    async def edit(
        self, chat_id: int, message_id: int, text: str, keyboard: Keyboard | None = None
    ) -> None:
        reply_markup = markup(keyboard) if keyboard and keyboard.inline else None
        with mapped_errors():
            await self.bot.edit_message_text(
                text,
                chat_id=chat_id,
                message_id=message_id,
                reply_markup=reply_markup,
                parse_mode=None,
            )

    async def send_location(self, chat_id: int, lat: float, lng: float) -> int | None:
        with mapped_errors():
            sent = await self.bot.send_location(chat_id, latitude=lat, longitude=lng)
        return getattr(sent, "message_id", None)

    async def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        await self.bot.answer_callback_query(callback_id, text=text)

    async def download(self, file_id: str, max_bytes: int | None = None) -> bytes:
        # AI-CONTEXT: errors use "from None" because aiogram file URLs embed the bot token.
        try:
            found = await self.bot.get_file(file_id)
        except TelegramBadRequest as failure:
            if "too big" in str(failure).lower():
                raise FileTooLarge("telegram file too big") from None
            raise FileUnavailable("telegram get_file refused") from None
        except Exception:
            raise FileUnavailable("telegram get_file failed") from None
        if max_bytes is not None and (found.file_size or 0) > max_bytes:
            raise FileTooLarge("telegram file too big")
        if not found.file_path:
            raise FileUnavailable("telegram file has no path")
        buffer = LimitedBuffer(max_bytes)
        try:
            await self.bot.download_file(found.file_path, destination=buffer)
        except FileTooLarge:
            raise FileTooLarge("telegram file too big") from None
        except Exception:
            raise FileUnavailable("telegram download failed") from None
        return buffer.getvalue()
