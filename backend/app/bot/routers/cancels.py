from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from app.bot.services import BotServices
from app.bot.texts import t
from app.core.orders.cancel_tap import (
    CANCEL_ACTIONS,
    CancelStep,
    CancelTapRefused,
    CancelTapResult,
)

ANSWER_ONLY = {
    CancelStep.REFUSED: "cancel_unavailable",
    CancelStep.ALREADY_CANCELLED: "cancel_already",
}
EDITS = {CancelStep.CANCELLED: "cancel_done", CancelStep.KEPT: "cancel_kept"}


async def render(query: CallbackQuery, services: BotServices, result: CancelTapResult) -> None:
    messenger = services.messenger
    chat_id = query.from_user.id
    locale = result.locale
    if result.step in ANSWER_ONLY:
        await messenger.answer_callback(query.id, t(locale, ANSWER_ONLY[result.step]))
        return
    await messenger.answer_callback(query.id)
    number = str(result.number)
    if result.step is CancelStep.PROMPT:
        text = t(locale, "cancel_prompt").format(number=number)
        await messenger.send(chat_id, text, result.keyboard)
    elif result.step is CancelStep.TOO_LATE:
        key = "cancel_too_late" if result.phone else "cancel_too_late_no_phone"
        await messenger.send(chat_id, t(locale, key).format(phone=result.phone))
    elif query.message is not None:
        text = t(locale, EDITS[result.step]).format(number=number)
        await messenger.edit(chat_id, query.message.message_id, text)


async def tapped(query: CallbackQuery, services: BotServices) -> None:
    if services.cancels is None or query.data is None:
        await services.messenger.answer_callback(query.id)
        return
    try:
        async with services.cancels() as taps:
            result = await taps.tap(query.from_user.id, query.data)
    except CancelTapRefused as refused:
        result = refused.result
    await render(query, services, result)


def build_router() -> Router:
    router = Router(name="cancels")
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    for action in CANCEL_ACTIONS:
        router.callback_query.register(tapped, F.data.startswith(f"{action}:"))
    return router
