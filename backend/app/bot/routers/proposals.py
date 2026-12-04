from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery

from app.bot.keyboards import main_menu
from app.bot.services import BotServices
from app.bot.texts import t
from app.core.voice.proposal_message import (
    PROPOSAL_ACTIONS,
    ProposalTapRefused,
    TapResult,
    TapStep,
    cart_keyboard,
)

ANSWERS = {
    TapStep.REFUSED: "proposal_refused",
    TapStep.DONE: "proposal_already_done",
    TapStep.STALE: "proposal_stale",
    TapStep.OPERATOR: "proposal_operator",
}
PREPAYMENT_REQUIRED = "order.prepayment_required"
REFUSALS = {
    "proposal.choice_pending": "proposal_refused_choice_pending",
    "proposal.empty": "proposal_refused_empty",
    "delivery.outside_zones": "proposal_refused_outside_zones",
    PREPAYMENT_REQUIRED: "proposal_refused_prepayment_required",
}


def answer_key(result: TapResult) -> str:
    if result.step is TapStep.REFUSED and result.reason in REFUSALS:
        return REFUSALS[result.reason]
    return ANSWERS[result.step]


def edited_text(result: TapResult) -> str:
    if result.added == 0:
        return t(result.locale, "proposal_open_shop_nothing_added")
    if result.skipped:
        template = t(result.locale, "proposal_open_shop_partly")
        return template.format(added=result.added, skipped=result.skipped)
    return t(result.locale, "proposal_open_shop")


async def render(query: CallbackQuery, services: BotServices, result: TapResult) -> None:
    messenger = services.messenger
    chat_id = query.from_user.id
    if result.step is TapStep.REPRICED and services.proposals is not None and result.proposal_id:
        async with services.proposals() as taps:
            await taps.repriced(result.proposal_id)
        await messenger.answer_callback(query.id, t(result.locale, "proposal_total_changed"))
        return
    if result.step is TapStep.REFUSED and result.notice and services.proposals is not None:
        async with services.proposals() as taps:
            await taps.renotice(result.proposal_id or "", result.notice)
    if result.step in ANSWERS:
        await messenger.answer_callback(query.id, t(result.locale, answer_key(result)))
        if result.step is TapStep.REFUSED and result.reason == PREPAYMENT_REQUIRED:
            async with services.chats() as chats:
                view = await chats.current(chat_id)
            await messenger.send(
                chat_id,
                t(result.locale, answer_key(result)),
                main_menu(result.locale, view.webapp_url),
            )
        return
    await messenger.answer_callback(query.id)
    if result.step is TapStep.ADDRESS:
        async with services.chats() as chats:
            view = await chats.current(chat_id)
        await messenger.send(
            chat_id,
            t(result.locale, "proposal_address_needed"),
            main_menu(result.locale, view.webapp_url),
        )
    elif result.step is TapStep.EDITED:
        await messenger.send(
            chat_id,
            edited_text(result),
            cart_keyboard(result),
        )


async def tapped(query: CallbackQuery, services: BotServices) -> None:
    if services.proposals is None or query.data is None:
        await services.messenger.answer_callback(query.id)
        return
    try:
        async with services.proposals() as taps:
            result = await taps.tap(query.from_user.id, query.data)
    except ProposalTapRefused as refused:
        result = refused.result
    await render(query, services, result)


def build_router() -> Router:
    router = Router(name="proposals")
    router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    for action in PROPOSAL_ACTIONS:
        router.callback_query.register(tapped, F.data.startswith(f"{action}:"))
    return router
