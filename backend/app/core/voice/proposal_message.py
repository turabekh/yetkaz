import logging
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from app.core.errors import DomainError
from app.core.ids import new_id
from app.core.jobs.registry import VOICE_PROPOSAL_SEND
from app.core.messaging.ports import (
    Button,
    Keyboard,
    MessageRejected,
    Messenger,
    RecipientUnreachable,
)
from app.core.notifications.service import format_total, pick_locale
from app.core.orders.cart import CartOwner
from app.core.settings.entities import is_https_url
from app.core.settings.registry import PROPOSAL_TEXTS
from app.core.telegram.service import CallbackOutcome, CallbackService
from app.core.voice.proposals import (
    ProposalAddressRequired,
    ProposalService,
    ProposalStale,
    ProposalView,
)

LOG = logging.getLogger(__name__)
TEXT_LIMIT = 4096
CHOOSE = "vpc"
CONFIRM = "vpo"
EDIT = "vpe"
CANCEL = "vpx"
REMOVE = "vpr"
OPERATOR = "vpp"
PROPOSAL_ACTIONS = (CHOOSE, CONFIRM, EDIT, CANCEL, REMOVE, OPERATOR)
CHOICES_PER_LINE = 3
REMOVE_BUTTONS = 10

TEXTS: dict[str, dict[str, str]] = {
    locale: {key: values[index] for key, values in PROPOSAL_TEXTS.items()}
    for index, locale in enumerate(("uz", "ru"))
}
TOTAL_CHANGED = "total_changed"
NOTICES = {
    "order.total_changed": TOTAL_CHANGED,
    "order.insufficient_stock": "out_of_stock",
    "order.below_minimum": "below_minimum",
}


def fill(texts: dict[str, str], key: str, **fields: Any) -> str:
    return texts[key].format(**fields)


class SettingsReader(Protocol):
    async def get(self, key: str, store_id: str) -> Any: ...


async def load_texts(settings: SettingsReader | None, store_id: str, locale: str) -> dict[str, str]:
    locale = pick_locale(locale)
    if settings is None:
        return dict(TEXTS[locale])
    loaded: dict[str, str] = {}
    for key, default in TEXTS[locale].items():
        value = await settings.get(f"notify.proposal_{key}_{locale}", store_id)
        loaded[key] = str(value) if value else default
    return loaded


def body_lines(view: ProposalView, texts: dict[str, str]) -> list[str]:
    rows: list[str] = []
    for line in view.lines:
        if line.status == "sure":
            total = format_total(line.line_total or 0)
            rows.append(fill(texts, "line", qty=line.qty_text, name=line.name, total=total))
        elif line.status == "choice":
            rows.append(fill(texts, "choice", phrase=line.phrase))
        elif line.status == "unavailable":
            rows.append(fill(texts, "unavailable", name=line.name or line.phrase))
        else:
            rows.append(fill(texts, "unknown", phrase=line.phrase))
    return rows


def footer_lines(view: ProposalView, texts: dict[str, str]) -> list[str]:
    subtotal = fill(texts, "subtotal", total=format_total(view.subtotal))
    rows: list[str]
    if view.outside_zones:
        rows = [subtotal, fill(texts, "outside")]
    elif view.delivery_fee is None or view.total is None:
        rows = [subtotal, fill(texts, "address_needed")]
    else:
        rows = [
            fill(texts, "delivery", fee=format_total(view.delivery_fee)),
            fill(texts, "total", total=format_total(view.total)),
        ]
    if view.below_minimum:
        rows.append(fill(texts, "below_minimum", total=format_total(view.min_total)))
    return rows


def render_text(
    view: ProposalView,
    texts: dict[str, str] | None = None,
    limit: int = TEXT_LIMIT,
    notice: str | None = None,
) -> str:
    return layout(view, texts, limit, notice)[0]


def layout(
    view: ProposalView,
    texts: dict[str, str] | None = None,
    limit: int = TEXT_LIMIT,
    notice: str | None = None,
) -> tuple[str, int]:
    texts = texts or TEXTS[pick_locale(view.locale)]
    head = [fill(texts, "title"), fill(texts, "subtitle"), ""]
    foot = ["", *footer_lines(view, texts)]
    if notice and notice != "below_minimum":
        foot.append(fill(texts, notice))
    rows = body_lines(view, texts)
    shown = len(rows)
    while True:
        middle = rows[:shown]
        hidden = len(rows) - shown
        if hidden:
            middle = [*middle, fill(texts, "more", count=hidden)]
        result = "\n".join([*head, *middle, *foot])
        if len(result) <= limit or shown == 0:
            return result[:limit], shown
        shown -= 1


def outcome_text(
    view: ProposalView, texts: dict[str, str], number: int | None, total: int | None
) -> str:
    if view.status == "confirmed":
        return fill(texts, "confirmed", number=number or "", total=format_total(total or 0))
    return fill(texts, view.status)


class TelegramCustomers(Protocol):
    async def by_telegram_id(self, store_id: str, telegram_id: int) -> Any: ...


@dataclass
class ProposalMessageService:
    proposals: ProposalService
    callbacks: CallbackService
    users: TelegramCustomers
    messenger: Messenger
    store_id: str
    settings: SettingsReader | None = None

    async def locale(self, chat_id: int) -> str:
        user = await self.users.by_telegram_id(self.store_id, chat_id)
        return pick_locale(getattr(user, "locale", None))

    async def keyboard(
        self,
        view: ProposalView,
        customer_id: str,
        texts: dict[str, str],
        shown: int | None = None,
    ) -> Keyboard:
        visible = view.lines if shown is None else view.lines[:shown]
        payload: dict[str, Any] = {
            "proposal_id": view.proposal_id,
            "customer_id": customer_id,
            "telegram_id": view.chat_id,
            "revision": view.revision,
        }
        rows: list[tuple[Button, ...]] = []
        for line in visible:
            if line.status != "choice":
                continue
            row = []
            for product_id, name, price in line.choices[:CHOICES_PER_LINE]:
                data = await self.callbacks.issue(
                    CHOOSE, {**payload, "line_id": line.line_id, "product_id": product_id}
                )
                row.append(Button(f"{name} {format_total(price)}", callback=data))
            rows.append(tuple(row))
        removable = [x for x in visible if x.status == "sure"][:REMOVE_BUTTONS]
        for line in removable:
            data = await self.callbacks.issue(REMOVE, {**payload, "line_id": line.line_id})
            rows.append((Button(fill(texts, "remove", name=line.name or ""), callback=data),))
        if view.can_confirm and view.total is not None:
            data = await self.callbacks.issue(CONFIRM, {**payload, "total": view.total})
            rows.append((Button(fill(texts, "confirm"), callback=data),))
        elif view.can_confirm and view.address_needed:
            data = await self.callbacks.issue(CONFIRM, {**payload, "total": None})
            rows.append((Button(fill(texts, "address"), callback=data),))
        rows.append(
            (
                Button(fill(texts, "edit"), callback=await self.callbacks.issue(EDIT, payload)),
                Button(fill(texts, "cancel"), callback=await self.callbacks.issue(CANCEL, payload)),
            )
        )
        rows.append(
            (
                Button(
                    fill(texts, "operator"), callback=await self.callbacks.issue(OPERATOR, payload)
                ),
            )
        )
        return Keyboard(tuple(rows), inline=True)

    async def send(
        self,
        proposal_id: str,
        fresh: bool = False,
        notice: str | None = None,
        strip_old: bool = True,
    ) -> None:
        proposal = await self.proposals.proposals.get(self.store_id, proposal_id)
        if proposal is None:
            return
        view = await self.proposals.render(proposal, await self.locale(proposal.chat_id))
        texts = await load_texts(self.settings, self.store_id, view.locale)
        keyboard: Keyboard | None = None
        if proposal.status == "open":
            message, shown = layout(view, texts, notice=notice if notice in texts else None)
            keyboard = await self.keyboard(view, proposal.customer_id, texts, shown)
        elif proposal.status == "confirmed" and proposal.order_id:
            order = await self.proposals.placement.get(
                CartOwner(user_id=proposal.customer_id), proposal.order_id
            )
            message = outcome_text(view, texts, order.number, order.total)
        else:
            message = outcome_text(view, texts, None, None)
        try:
            await self.deliver(proposal, message, keyboard, fresh, notice, strip_old)
        except RecipientUnreachable:
            LOG.warning("proposal %s: chat unreachable, not retrying", proposal.id)

    async def deliver(
        self,
        proposal: Any,
        message: str,
        keyboard: Keyboard | None,
        fresh: bool,
        notice: str | None,
        strip_old: bool,
    ) -> None:
        if proposal.message_id is not None and not fresh:
            try:
                await self.messenger.edit(proposal.chat_id, proposal.message_id, message, keyboard)
                return
            except MessageRejected:
                if proposal.status == "open":
                    await self.proposals.bump(self.store_id, proposal.id)
                    await self.send(proposal.id, fresh=True, notice=notice, strip_old=False)
                    return
        elif proposal.message_id is not None and strip_old:
            with suppress(MessageRejected):
                await self.messenger.edit(proposal.chat_id, proposal.message_id, message, None)
        message_id = await self.messenger.send(proposal.chat_id, message, keyboard)
        if message_id is not None:
            await self.proposals.set_message(self.store_id, proposal.id, message_id)


class TapStep(StrEnum):
    UPDATED = "updated"
    CONFIRMED = "confirmed"
    EDITED = "edited"
    CANCELLED = "cancelled"
    ADDRESS = "address"
    REFUSED = "refused"
    REPRICED = "repriced"
    STALE = "stale"
    OPERATOR = "operator"
    DONE = "done"


@dataclass(frozen=True)
class TapResult:
    step: TapStep
    locale: str
    cart_url: str | None = None
    reason: str | None = None
    proposal_id: str | None = None
    cart_label: str | None = None
    notice: str | None = None
    added: int = 0
    skipped: int = 0


class ProposalTapRefused(Exception):
    def __init__(self, result: TapResult) -> None:
        super().__init__(result.step.value)
        self.result = result


@dataclass
class ProposalTapService:
    proposals: ProposalService
    callbacks: CallbackService
    users: TelegramCustomers
    store_id: str
    settings: SettingsReader | None = None

    async def renotice(self, proposal_id: str, notice: str) -> None:
        await self.proposals.jobs.enqueue(
            VOICE_PROPOSAL_SEND,
            {"proposal_id": proposal_id, "version": new_id(), "notice": notice},
            self.store_id,
        )

    async def repriced(self, proposal_id: str) -> None:
        await self.renotice(proposal_id, TOTAL_CHANGED)

    async def reopen(self, telegram_id: int) -> bool:
        user = await self.users.by_telegram_id(self.store_id, telegram_id)
        proposal = (
            await self.proposals.open_for(self.store_id, user.id) if user is not None else None
        )
        if proposal is None:
            return False
        bumped = await self.proposals.bump(self.store_id, proposal.id) or proposal
        await self.proposals.jobs.enqueue(
            VOICE_PROPOSAL_SEND,
            {"proposal_id": proposal.id, "version": f"reopen-{bumped.revision}", "fresh": True},
            self.store_id,
        )
        return True

    async def tap(self, telegram_id: int, data: str) -> TapResult:
        user = await self.users.by_telegram_id(self.store_id, telegram_id)
        locale = pick_locale(getattr(user, "locale", None))
        refused = TapResult(TapStep.REFUSED, locale)
        if user is None:
            return refused
        stored = await self.callbacks.peek(data)
        if stored is None:
            return TapResult(TapStep.DONE, locale)
        payload = stored.payload
        if payload.get("telegram_id") != telegram_id or payload.get("customer_id") != user.id:
            return refused
        proposal_id = str(payload.get("proposal_id"))
        revision = payload.get("revision")
        try:
            await self.proposals.check_revision(
                self.store_id, user.id, proposal_id, revision if isinstance(revision, str) else None
            )
        except ProposalStale:
            return TapResult(TapStep.STALE, locale, proposal_id=proposal_id)
        except DomainError:
            return refused
        outcome, _ = await self.callbacks.consume(data)
        if outcome is not CallbackOutcome.DONE:
            return TapResult(TapStep.DONE, locale)
        try:
            return await self.apply(stored.action, payload, user.id, proposal_id, locale)
        except ProposalAddressRequired as error:
            raise ProposalTapRefused(TapResult(TapStep.ADDRESS, locale)) from error
        except DomainError as error:
            reason = str((error.fields or {}).get("reason") or error.code)
            step = TapStep.REPRICED if reason == f"order.{TOTAL_CHANGED}" else TapStep.REFUSED
            if reason == ProposalStale.code:
                step = TapStep.STALE
            result = TapResult(
                step, locale, reason=reason, proposal_id=proposal_id, notice=NOTICES.get(reason)
            )
            raise ProposalTapRefused(result) from error

    async def apply(
        self,
        action: str,
        payload: dict[str, Any],
        customer_id: str,
        proposal_id: str,
        locale: str,
    ) -> TapResult:
        service = self.proposals
        if action == CHOOSE:
            await service.choose(
                self.store_id,
                customer_id,
                proposal_id,
                str(payload.get("line_id")),
                str(payload.get("product_id")),
            )
            return TapResult(TapStep.UPDATED, locale)
        if action == REMOVE:
            await service.remove_line(
                self.store_id, customer_id, proposal_id, str(payload.get("line_id"))
            )
            return TapResult(TapStep.UPDATED, locale)
        if action == OPERATOR:
            await service.to_operator(self.store_id, customer_id, proposal_id)
            return TapResult(TapStep.OPERATOR, locale)
        if action == CONFIRM:
            shown = payload.get("total")
            revision = payload.get("revision")
            await service.confirm(
                self.store_id,
                customer_id,
                proposal_id,
                shown if isinstance(shown, int) else None,
                revision if isinstance(revision, str) and revision else None,
            )
            return TapResult(TapStep.CONFIRMED, locale)
        if action == EDIT:
            edited = await service.edit(self.store_id, customer_id, proposal_id)
            url = edited.cart_url
            texts = await load_texts(self.settings, self.store_id, locale)
            return TapResult(
                TapStep.EDITED,
                locale,
                cart_url=url if is_https_url(url or "") else None,
                cart_label=fill(texts, "open_cart"),
                added=edited.added,
                skipped=edited.skipped,
            )
        await service.cancel(self.store_id, customer_id, proposal_id)
        return TapResult(TapStep.CANCELLED, locale)


def cart_keyboard(result: TapResult) -> Keyboard | None:
    if not result.cart_url:
        return None
    label = result.cart_label or fill(TEXTS[pick_locale(result.locale)], "open_cart")
    return Keyboard(((Button(label, webapp_url=result.cart_url),),), inline=True)
