from typing import Any

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

from app.bot.keyboards import address_landmark_keyboard, address_phone_keyboard, main_menu
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES, menu_labels, t
from app.core.accounts.address_drafts import STEP_LANDMARK, STEP_PHONE, AddressDraft
from app.core.accounts.addresses import Address
from app.core.accounts.errors import (
    AddressAccountInactive,
    AddressContactNotOwn,
    AddressDraftMissing,
    AddressLandmarkInvalid,
    AddressLimit,
    AddressPinInvalid,
    PhoneInvalid,
    TelegramAccountTaken,
)
from app.core.messaging.ports import Keyboard
from app.core.telegram.service import ChatView

ERROR_TEXTS: dict[type[Exception], str] = {
    AddressLandmarkInvalid: "address_landmark_invalid",
    PhoneInvalid: "address_phone_invalid",
    AddressPinInvalid: "address_pin_invalid",
    AddressLimit: "address_limit",
    AddressDraftMissing: "address_expired",
}
MENU_KEYS = (
    "menu_shop",
    "menu_orders",
    "menu_help",
    "menu_language",
    "menu_send_address",
    "menu_addresses",
    "address_cancel",
    "address_share_phone",
)


def reserved_labels() -> set[str]:
    return {catalogue[key] for catalogue in CATALOGUES.values() for key in MENU_KEYS}


async def chat_view(services: BotServices, chat_id: int) -> ChatView:
    async with services.chats() as chats:
        return await chats.current(chat_id)


async def reply(
    services: BotServices, chat_id: int, text: str, keyboard: Keyboard | None = None
) -> None:
    await services.messenger.send(chat_id, text, keyboard)


async def reply_menu(services: BotServices, chat_id: int, view: ChatView, text: str) -> None:
    await reply(services, chat_id, text, main_menu(view.locale, view.webapp_url))


def sender_id(message: Message) -> int:
    return message.from_user.id if message.from_user else message.chat.id


def render_list(locale: str | None, addresses: list[Address]) -> str:
    if not addresses:
        return t(locale, "address_list_empty")
    lines = [t(locale, "address_list_title")]
    for number, address in enumerate(addresses, start=1):
        line = t(locale, "address_list_item").format(
            number=number, landmark=address.landmark, phone=address.phone
        )
        if address.is_default:
            line = f"{line} {t(locale, 'address_default_mark')}"
        lines.append(line)
    return "\n".join(lines)


async def active_draft(message: Message, services: BotServices) -> dict[str, Any] | bool:
    if services.addresses is None:
        return False
    async with services.addresses() as drafts:
        draft, expired = await drafts.lookup(sender_id(message))
    if draft is None and not expired:
        return False
    return {"draft": draft}


async def unavailable(services: BotServices, message: Message) -> bool:
    if services.addresses is not None:
        return False
    view = await chat_view(services, message.chat.id)
    await reply_menu(services, message.chat.id, view, t(view.locale, "address_unavailable"))
    return True


async def location(message: Message, services: BotServices) -> None:
    if (
        await unavailable(services, message)
        or message.location is None
        or services.addresses is None
    ):
        return
    view = await chat_view(services, message.chat.id)
    try:
        async with services.addresses() as drafts:
            await drafts.create_from_location(
                sender_id(message), message.location.latitude, message.location.longitude
            )
    except AddressPinInvalid:
        await reply_menu(services, message.chat.id, view, t(view.locale, "address_pin_invalid"))
        return
    await reply(
        services,
        message.chat.id,
        t(view.locale, "address_ask_landmark"),
        address_landmark_keyboard(view.locale),
    )


async def saved(message: Message, services: BotServices) -> None:
    if await unavailable(services, message) or services.addresses is None:
        return
    view = await chat_view(services, message.chat.id)
    async with services.addresses() as drafts:
        addresses = await drafts.saved(sender_id(message))
    await reply_menu(services, message.chat.id, view, render_list(view.locale, addresses))


async def cancel(message: Message, services: BotServices) -> None:
    view = await chat_view(services, message.chat.id)
    had_draft = False
    if services.addresses is not None:
        async with services.addresses() as drafts:
            had_draft = await drafts.cancel(sender_id(message))
    key = "address_cancelled" if had_draft else "welcome"
    await reply_menu(services, message.chat.id, view, t(view.locale, key))


async def save_draft(
    message: Message, services: BotServices, view: ChatView, phone: str, contact: bool
) -> Address:
    assert services.addresses is not None
    user = message.from_user
    attempts = 2
    for attempt in range(attempts):
        try:
            async with services.addresses() as drafts:
                return await drafts.finish(
                    sender_id(message),
                    phone,
                    full_name=user.full_name if user else None,
                    locale=view.locale,
                    contact=contact,
                    contact_owner_id=message.contact.user_id if message.contact else None,
                )
        except TelegramAccountTaken:
            # AI-CONTEXT: the failed insert aborts the transaction; retry in a fresh scope.
            if attempt == attempts - 1:
                raise
    raise AssertionError("unreachable")


async def finish(
    message: Message, services: BotServices, view: ChatView, phone: str, contact: bool = False
) -> None:
    assert services.addresses is not None
    try:
        address = await save_draft(message, services, view, phone, contact)
    except PhoneInvalid:
        await reply(
            services,
            message.chat.id,
            t(view.locale, "address_phone_invalid"),
            address_phone_keyboard(view.locale),
        )
        return
    except AddressContactNotOwn:
        await reply(
            services,
            message.chat.id,
            t(view.locale, "address_contact_not_own"),
            address_phone_keyboard(view.locale),
        )
        return
    except AddressAccountInactive:
        async with services.addresses() as drafts:
            await drafts.cancel(sender_id(message))
        await reply_menu(
            services, message.chat.id, view, t(view.locale, "address_account_inactive")
        )
        return
    except (AddressLimit, AddressDraftMissing) as error:
        async with services.addresses() as drafts:
            await drafts.cancel(sender_id(message))
        await reply_menu(services, message.chat.id, view, t(view.locale, ERROR_TEXTS[type(error)]))
        return
    text = t(view.locale, "address_saved").format(landmark=address.landmark)
    await reply_menu(services, message.chat.id, view, text)
    if services.proposals is not None:
        async with services.proposals() as taps:
            reopened = await taps.reopen(sender_id(message))
        if reopened:
            await reply(services, message.chat.id, t(view.locale, "proposal_confirm_again"))


async def draft_text(message: Message, services: BotServices, draft: AddressDraft | None) -> None:
    view = await chat_view(services, message.chat.id)
    if draft is None:
        await reply_menu(services, message.chat.id, view, t(view.locale, "address_expired"))
        return
    if draft.step == STEP_PHONE:
        await finish(message, services, view, message.text or "")
        return
    assert services.addresses is not None
    try:
        async with services.addresses() as drafts:
            await drafts.set_landmark(sender_id(message), message.text or "")
    except AddressLandmarkInvalid:
        await reply(
            services,
            message.chat.id,
            t(view.locale, "address_landmark_invalid"),
            address_landmark_keyboard(view.locale),
        )
        return
    except AddressDraftMissing:
        await reply_menu(services, message.chat.id, view, t(view.locale, "address_expired"))
        return
    await reply(
        services,
        message.chat.id,
        t(view.locale, "address_ask_phone"),
        address_phone_keyboard(view.locale),
    )


async def contact(message: Message, services: BotServices) -> None:
    if await unavailable(services, message) or message.contact is None:
        return
    view = await chat_view(services, message.chat.id)
    assert services.addresses is not None
    async with services.addresses() as drafts:
        draft, expired = await drafts.lookup(sender_id(message))
    if draft is None or draft.step != STEP_PHONE:
        key = "address_expired" if expired else "address_share_location_first"
        if draft is None and message.contact.user_id != sender_id(message):
            await reply(services, message.chat.id, t(view.locale, "address_contact_not_own"))
            return
        if draft is not None and draft.step == STEP_LANDMARK:
            await reply(
                services,
                message.chat.id,
                t(view.locale, "address_ask_landmark"),
                address_landmark_keyboard(view.locale),
            )
            return
        await reply_menu(services, message.chat.id, view, t(view.locale, key))
        return
    await finish(message, services, view, message.contact.phone_number, contact=True)


def build_router() -> Router:
    router = Router(name="addresses")
    router.message.filter(F.chat.type == ChatType.PRIVATE)
    router.message.register(location, F.location)
    router.message.register(contact, F.contact)
    router.message.register(saved, F.text.in_(menu_labels("menu_addresses")))
    router.message.register(cancel, F.text.in_(menu_labels("address_cancel")))
    router.message.register(
        draft_text,
        F.text,
        ~F.text.startswith("/"),
        ~F.text.in_(reserved_labels()),
        active_draft,
    )
    return router
