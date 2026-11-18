from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from app.bot.keyboards import main_menu
from app.bot.services import BotServices
from app.bot.texts import t
from app.core.accounts.entities import User
from app.core.accounts.errors import TelegramLinkExpired, TelegramLinkInvalid, TooManyAttempts

LINK_ERRORS: dict[type[Exception], str] = {
    TelegramLinkInvalid: "link_invalid",
    TelegramLinkExpired: "link_expired",
    TooManyAttempts: "link_throttled",
}


async def try_link(services: BotServices, telegram_id: int, code: str) -> User | str:
    if services.links is None:
        return "link_unavailable"
    try:
        async with services.links() as links:
            return await links.link_by_code(telegram_id, code)
    except (TelegramLinkInvalid, TelegramLinkExpired, TooManyAttempts) as error:
        return LINK_ERRORS[type(error)]


def linked_text(user: User) -> str:
    name = user.username or user.full_name or ""
    return t(user.locale, "link_done").format(username=name)


async def link_and_reply(services: BotServices, message: Message, code: str) -> bool:
    telegram_id = message.from_user.id if message.from_user else message.chat.id
    outcome = await try_link(services, telegram_id, code)
    async with services.chats() as chats:
        view = await chats.current(message.chat.id)
    if isinstance(outcome, str):
        await services.messenger.send(message.chat.id, t(view.locale, outcome))
        return False
    await services.messenger.send(
        message.chat.id, linked_text(outcome), main_menu(outcome.locale, view.webapp_url)
    )
    return True


async def link_command(message: Message, command: CommandObject, services: BotServices) -> None:
    code = (command.args or "").strip()
    if not code:
        async with services.chats() as chats:
            view = await chats.current(message.chat.id)
        await services.messenger.send(message.chat.id, t(view.locale, "link_usage"))
        return
    await link_and_reply(services, message, code)


def build_router() -> Router:
    router = Router(name="link")
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    router.message.register(link_command, Command("link"))
    return router
