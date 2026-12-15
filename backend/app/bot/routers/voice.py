from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import Message, Voice

from app.bot.keyboards import main_menu
from app.bot.services import BotServices
from app.bot.texts import t
from app.core.accounts.errors import TelegramAccountTaken
from app.core.voice.entities import IntakeResult, TelegramSender, VoiceMessage
from app.core.voice.errors import (
    VoiceAccountInactive,
    VoiceOrdersOff,
    VoiceTooLarge,
    VoiceTooLong,
    VoiceTooMany,
)
from app.core.voice.intake import language_locale

MEGABYTE = 1024 * 1024


def sender_of(message: Message) -> TelegramSender:
    author = message.from_user
    if author is None:
        return TelegramSender(message.chat.id)
    return TelegramSender(author.id, author.full_name or None, author.language_code)


def voice_of(message: Message, voice: Voice) -> VoiceMessage:
    return VoiceMessage(
        message.chat.id,
        message.message_id,
        voice.file_id,
        voice.file_unique_id,
        voice.duration,
        voice.mime_type,
        voice.file_size,
    )


async def stored_locale(services: BotServices, message: Message) -> str | None:
    async with services.chats() as chats:
        return (await chats.current(message.chat.id)).locale


async def chat_locale(services: BotServices, message: Message) -> str:
    locale = await stored_locale(services, message)
    if locale in ("uz", "ru"):
        return locale
    return language_locale(message.from_user.language_code if message.from_user else None)


async def receive(
    services: BotServices, message: Message, voice: Voice, locale: str | None
) -> IntakeResult:
    assert services.voice is not None
    attempts = 2
    for attempt in range(attempts):
        try:
            async with services.voice() as intake:
                return await intake.receive(sender_of(message), voice_of(message, voice), locale)
        except TelegramAccountTaken:
            # AI-CONTEXT: the failed customer insert aborts the transaction; retry in a fresh scope.
            if attempt == attempts - 1:
                raise
    raise AssertionError("unreachable")


def megabytes(max_bytes: str) -> str:
    return str(max(1, int(max_bytes) // MEGABYTE))


async def orders_off(services: BotServices, message: Message) -> None:
    async with services.chats() as chats:
        view = await chats.current(message.chat.id)
    locale = await chat_locale(services, message)
    await services.messenger.send(
        message.chat.id, t(locale, "voice_orders_off"), main_menu(locale, view.webapp_url)
    )


async def received(message: Message, services: BotServices) -> None:
    chat_id = message.chat.id
    if services.voice is None or message.voice is None:
        await services.messenger.send(
            chat_id, t(await chat_locale(services, message), "voice_soon")
        )
        return
    try:
        result = await receive(
            services, message, message.voice, await stored_locale(services, message)
        )
    except VoiceOrdersOff:
        await orders_off(services, message)
        return
    except VoiceTooLong as refused:
        text = t(await chat_locale(services, message), "voice_too_long")
        await services.messenger.send(
            chat_id, text.format(max=(refused.fields or {})["max_seconds"])
        )
        return
    except VoiceTooLarge as refused:
        limit = megabytes((refused.fields or {})["max_bytes"])
        text = t(await chat_locale(services, message), "voice_too_large")
        await services.messenger.send(chat_id, text.format(max=limit))
        return
    except VoiceAccountInactive:
        text = t(await chat_locale(services, message), "voice_account_inactive")
        await services.messenger.send(chat_id, text)
        return
    except VoiceTooMany:
        text = t(await chat_locale(services, message), "voice_too_many")
        await services.messenger.send(chat_id, text)
        return
    ack = "voice_ack_follow_up" if result.follow_up else "voice_ack"
    await services.messenger.send(chat_id, t(result.locale, ack))


async def not_voice(message: Message, services: BotServices) -> None:
    text = t(await chat_locale(services, message), "voice_only")
    await services.messenger.send(message.chat.id, text)


def build_router() -> Router:
    router = Router(name="voice")
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    router.message.register(received, F.voice)
    router.message.register(not_voice, F.video_note)
    router.message.register(not_voice, F.audio)
    return router
