from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from app.bot.services import BotServices
from app.bot.texts import t
from app.core.fulfilment.substitution_notify import SUBSTITUTION_ACTION, TAP_ALREADY, TapRefused


async def answered(query: CallbackQuery, services: BotServices) -> None:
    if services.substitutions is None or query.data is None:
        await services.messenger.answer_callback(query.id)
        return
    try:
        async with services.substitutions() as taps:
            result = await taps.tap(query.from_user.id, query.data)
    except TapRefused as refused:
        await services.messenger.answer_callback(query.id, t(refused.locale, TAP_ALREADY))
        return
    await services.messenger.answer_callback(query.id, t(result.locale, result.key))


def build_router() -> Router:
    router = Router(name="substitutions")
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    router.callback_query.register(answered, F.data.startswith(f"{SUBSTITUTION_ACTION}:"))
    return router
