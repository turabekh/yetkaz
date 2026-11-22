from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

from app.bot.routers.addresses import active_draft, reserved_labels
from app.bot.routers.customer import unknown
from app.bot.routers.voice import chat_locale, sender_of, stored_locale
from app.bot.services import BotServices
from app.bot.texts import t
from app.core.accounts.errors import TelegramAccountTaken
from app.core.voice.entities import IntakeResult, TextMessage
from app.core.voice.errors import (
    TextOrderAcknowledgement,
    TextOrdersOff,
    TextOrderTooLong,
    TextOrderTooShort,
    VoiceAccountInactive,
    VoiceTooMany,
)

REFUSALS: dict[type[Exception], str] = {
    TextOrderTooLong: "text_too_long",
    VoiceAccountInactive: "voice_account_inactive",
    VoiceTooMany: "text_too_many",
}


async def intake_ready(message: Message, services: BotServices) -> bool:
    return services.voice is not None


async def no_address_draft(message: Message, services: BotServices) -> bool:
    return await active_draft(message, services) is False


def text_of(message: Message) -> TextMessage:
    return TextMessage(message.chat.id, message.message_id, message.text or "")


async def receive(services: BotServices, message: Message, locale: str | None) -> IntakeResult:
    assert services.voice is not None
    attempts = 2
    for attempt in range(attempts):
        try:
            async with services.voice() as intake:
                return await intake.receive_text(sender_of(message), text_of(message), locale)
        except TelegramAccountTaken:
            # AI-CONTEXT: the failed customer insert aborts the transaction; retry in a fresh scope.
            if attempt == attempts - 1:
                raise
    raise AssertionError("unreachable")


async def typed(message: Message, services: BotServices) -> None:
    chat_id = message.chat.id
    try:
        result = await receive(services, message, await stored_locale(services, message))
    except TextOrderAcknowledgement as ack:
        key = "text_ack_confirm_hint" if ack.open_proposal else "text_ack_thanks"
        await services.messenger.send(chat_id, t(ack.locale, key))
        return
    except (TextOrdersOff, TextOrderTooShort):
        await unknown(message, services)
        return
    except (TextOrderTooLong, VoiceAccountInactive, VoiceTooMany) as refused:
        key = REFUSALS[type(refused)]
        text = t(await chat_locale(services, message), key)
        await services.messenger.send(chat_id, text.format(**(refused.fields or {})))
        return
    ack = "voice_ack_follow_up" if result.follow_up else "text_ack"
    await services.messenger.send(chat_id, t(result.locale, ack))


def build_router() -> Router:
    router = Router(name="text_orders")
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    router.message.register(
        typed,
        F.text,
        ~F.text.startswith("/"),
        ~F.text.in_(reserved_labels()),
        intake_ready,
        no_address_draft,
    )
    return router
