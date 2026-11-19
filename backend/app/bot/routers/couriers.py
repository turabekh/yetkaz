import contextlib

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from app.bot.services import BotServices
from app.bot.texts import t
from app.core.delivery.courier_card import COURIER_ACTION, TAP_ALREADY, CourierTapRefused
from app.core.messaging.ports import MessageRejected, RecipientUnreachable


async def tapped(query: CallbackQuery, services: BotServices) -> None:
    if services.couriers is None or query.data is None:
        await services.messenger.answer_callback(query.id)
        return
    try:
        async with services.couriers() as taps:
            result = await taps.tap(query.from_user.id, query.data)
    except CourierTapRefused as refused:
        await services.messenger.answer_callback(query.id, t(refused.locale, TAP_ALREADY))
        return
    if result.edit is not None:
        edit = result.edit
        with contextlib.suppress(RecipientUnreachable, MessageRejected):
            await services.messenger.edit(edit.chat_id, edit.message_id, edit.text, edit.keyboard)
    await services.messenger.answer_callback(query.id, t(result.locale, result.key))


def build_router() -> Router:
    router = Router(name="couriers")
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    router.callback_query.register(tapped, F.data.startswith(f"{COURIER_ACTION}:"))
    return router
