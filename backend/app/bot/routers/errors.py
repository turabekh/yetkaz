import logging

from aiogram.types import ErrorEvent, Update

from app.bot.services import BotServices
from app.bot.texts import t

log = logging.getLogger("app.bot")


def chat_of(update: Update) -> int | None:
    if update.message is not None:
        return update.message.chat.id
    query = update.callback_query
    if query is not None and query.message is not None:
        return query.message.chat.id
    if query is not None:
        return query.from_user.id
    return None


async def locale_of(services: BotServices, chat_id: int) -> str | None:
    try:
        async with services.chats() as chats:
            return (await chats.current(chat_id)).locale
    except Exception:
        log.exception("bot locale lookup failed in error handler")
        return None


async def on_error(event: ErrorEvent, services: BotServices) -> bool:
    log.error("bot update failed", exc_info=event.exception)
    chat_id = chat_of(event.update)
    if chat_id is None:
        return True
    locale = await locale_of(services, chat_id)
    try:
        await services.messenger.send(chat_id, t(locale, "error_generic"))
    except Exception:
        log.exception("bot error reply failed")
    return True
