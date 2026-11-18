import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message

from app.bot.keyboards import language_picker, main_menu
from app.bot.routers.link import link_and_reply
from app.bot.services import BotServices
from app.bot.texts import menu_labels, t
from app.core.accounts.telegram_link import LINK_START_PREFIX
from app.core.messaging.ports import Keyboard
from app.core.settings.entities import is_https_url
from app.core.telegram.service import SET_LANGUAGE, CallbackOutcome, ChatView, TelegramChatService

log = logging.getLogger("app.bot")


async def picker(chats: TelegramChatService) -> Keyboard:
    return language_picker(await chats.language_choices())


async def send_picker(services: BotServices, chat_id: int, keyboard: Keyboard) -> None:
    await services.messenger.send(chat_id, t("uz", "choose_language"), keyboard)


async def show_menu(services: BotServices, chat_id: int, view: ChatView, key: str) -> None:
    text = t(view.locale, key)
    await services.messenger.send(chat_id, text, main_menu(view.locale, view.webapp_url))


async def start(message: Message, command: CommandObject, services: BotServices) -> None:
    args = (command.args or "").strip()
    if args.startswith(LINK_START_PREFIX) and await link_and_reply(services, message, args):
        return
    keyboard = None
    async with services.chats() as chats:
        view = await chats.start(message.chat.id)
        if view.locale is None:
            keyboard = await picker(chats)
    if keyboard is not None:
        await send_picker(services, message.chat.id, keyboard)
        return
    await show_menu(services, message.chat.id, view, "welcome")


async def language(message: Message, services: BotServices) -> None:
    async with services.chats() as chats:
        await chats.start(message.chat.id)
        keyboard = await picker(chats)
    await send_picker(services, message.chat.id, keyboard)


async def language_chosen(query: CallbackQuery, services: BotServices) -> None:
    async with services.chats() as chats:
        result = await chats.choose_language(query.from_user.id, query.data or "")
    locale = result.view.locale
    if result.outcome is not CallbackOutcome.DONE:
        await services.messenger.answer_callback(query.id, t(locale, result.outcome.value))
        return
    await services.messenger.answer_callback(query.id)
    if query.message is not None:
        chat_id = query.message.chat.id
        try:
            await services.messenger.edit(
                chat_id, query.message.message_id, t(locale, "language_set")
            )
        except Exception:
            log.warning("could not edit the language picker message", exc_info=True)
        await show_menu(services, chat_id, result.view, "welcome")


async def help_(message: Message, services: BotServices) -> None:
    async with services.chats() as chats:
        view = await chats.current(message.chat.id)
    key = "help" if is_https_url(view.webapp_url) else "help_shop_soon"
    await show_menu(services, message.chat.id, view, key)


async def orders(message: Message, services: BotServices) -> None:
    async with services.chats() as chats:
        view = await chats.current(message.chat.id)
    await show_menu(services, message.chat.id, view, "orders_soon")


async def voice(message: Message, services: BotServices) -> None:
    async with services.chats() as chats:
        view = await chats.current(message.chat.id)
    await show_menu(services, message.chat.id, view, "voice_soon")


async def unknown(message: Message, services: BotServices) -> None:
    async with services.chats() as chats:
        view = await chats.current(message.chat.id)
    await show_menu(services, message.chat.id, view, "unknown")


def build_router() -> Router:
    router = Router(name="customer")
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    router.message.register(start, CommandStart())
    router.message.register(language, Command("language"))
    router.message.register(language, F.text.in_(menu_labels("menu_language")))
    router.callback_query.register(language_chosen, F.data.startswith(f"{SET_LANGUAGE}:"))
    router.message.register(help_, Command("help"))
    router.message.register(help_, F.text.in_(menu_labels("menu_help")))
    router.message.register(orders, F.text.in_(menu_labels("menu_orders")))
    router.message.register(voice, F.voice)
    router.message.register(unknown)
    return router
