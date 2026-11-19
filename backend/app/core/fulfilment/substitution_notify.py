from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol

from app.core.errors import DomainError
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.messaging.ports import (
    Button,
    Keyboard,
    MessageRejected,
    Messenger,
    RecipientUnreachable,
)
from app.core.notifications.service import format_total, pick_locale, render
from app.core.orders.machine import Actor
from app.core.orders.status import OrderActor
from app.core.settings.registry import REGISTRY
from app.core.settings.service import SettingsService
from app.core.telegram.service import CallbackOutcome, CallbackService

SUBSTITUTION_ACTION = "sub"
APPROVE = "approve"
REJECT = "reject"
PENDING = "pending"

TAP_DONE = "sub_done"
TAP_ALREADY = "sub_already_done"


@dataclass(frozen=True)
class RequestNotice:
    request_id: str
    store_id: str
    order_id: str
    kind: str
    status: str
    product_uz: str
    product_ru: str
    substitute_uz: str | None
    substitute_ru: str | None
    unit: str
    qty: Decimal
    line_total: int
    expires_at: datetime | None
    telegram_id: int | None
    locale: str
    chat_id: int | None
    message_id: int | None
    answered_at: datetime | None = None


class RequestNoticeRepo(Protocol):
    async def notice(self, store_id: str, request_id: str) -> RequestNotice | None: ...

    async def set_message(
        self, store_id: str, request_id: str, chat_id: int, message_id: int
    ) -> None: ...


class TelegramCustomers(Protocol):
    async def by_telegram_id(self, store_id: str, telegram_id: int) -> Any: ...


class Answerer(Protocol):
    async def answer(
        self, order_id: str, request_id: str, approve: bool, actor: OrderActor
    ) -> Any: ...


def show_qty(qty: Decimal, word: str) -> str:
    text = format(qty.normalize(), "f").replace(".", ",")
    return f"{text} {word}".rstrip()


def names(notice: RequestNotice, locale: str) -> tuple[str, str]:
    if locale == "ru":
        return notice.product_ru or notice.product_uz, notice.substitute_ru or (
            notice.substitute_uz or ""
        )
    return notice.product_uz, notice.substitute_uz or ""


class Sent(StrEnum):
    SENT = "sent"
    EDITED = "edited"
    SKIPPED = "skipped"


@dataclass
class SubstitutionNotifier:
    repo: RequestNoticeRepo
    settings: SettingsService
    messenger: Messenger
    callbacks: CallbackService

    async def text(self, key: str, store_id: str) -> str:
        if key not in REGISTRY:
            return ""
        return str(await self.settings.get(key, store_id) or "")

    async def notify(self, store_id: str, request_id: str) -> Sent:
        notice = await self.repo.notice(store_id, request_id)
        if notice is None:
            return Sent.SKIPPED
        locale = pick_locale(notice.locale)
        product, substitute = names(notice, locale)
        if notice.status != PENDING:
            if notice.chat_id is None or notice.message_id is None:
                return Sent.SKIPPED
            key = f"notify.sub_outcome_{outcome_of(notice)}_{locale}"
            text = render(await self.text(key, store_id), {"product": product})
            try:
                await self.messenger.edit(notice.chat_id, notice.message_id, text)
            except (RecipientUnreachable, MessageRejected):
                return Sent.SKIPPED
            return Sent.EDITED
        if notice.telegram_id is None or notice.message_id is not None:
            return Sent.SKIPPED
        minutes = 0
        if notice.expires_at is not None:
            left = notice.expires_at - self.callbacks.clock.now()
            minutes = max(1, round(left.total_seconds() / 60))
        unit_word = await self.text(f"notify.unit_{notice.unit}_{locale}", store_id)
        text = render(
            await self.text(f"notify.{notice.kind}_{locale}", store_id),
            {
                "product": product,
                "substitute": substitute,
                "qty": show_qty(notice.qty, unit_word or notice.unit),
                "price": format_total(notice.line_total),
                "minutes": str(minutes),
            },
        )
        if not text:
            return Sent.SKIPPED
        row = []
        for decision in (APPROVE, REJECT):
            row.append(
                Button(
                    await self.text(f"notify.sub_{decision}_{locale}", store_id),
                    callback=await self.callbacks.issue(
                        SUBSTITUTION_ACTION,
                        {
                            "request_id": request_id,
                            "order_id": notice.order_id,
                            "decision": decision,
                        },
                    ),
                )
            )
        keyboard = Keyboard((tuple(row),), inline=True)
        try:
            message_id = await self.messenger.send(notice.telegram_id, text, keyboard)
        except (RecipientUnreachable, MessageRejected):
            return Sent.SKIPPED
        if message_id is not None:
            await self.repo.set_message(store_id, request_id, notice.telegram_id, message_id)
        return Sent.SENT


def outcome_of(notice: RequestNotice) -> str:
    if notice.status in ("approved", "rejected"):
        return notice.status
    if (
        notice.expires_at is not None
        and notice.answered_at is not None
        and notice.answered_at < notice.expires_at
    ):
        return "closed"
    return "expired"


@dataclass(frozen=True)
class TapResult:
    outcome: CallbackOutcome
    locale: str

    @property
    def key(self) -> str:
        return TAP_DONE if self.outcome is CallbackOutcome.DONE else TAP_ALREADY


class TapRefused(Exception):
    def __init__(self, locale: str, error: DomainError) -> None:
        super().__init__(error.code)
        self.locale = locale
        self.error = error


@dataclass
class SubstitutionTapService:
    callbacks: CallbackService
    users: TelegramCustomers
    picking: Answerer
    notices: RequestNoticeRepo
    store_id: str

    async def tap(self, telegram_id: int, data: str) -> TapResult:
        user = await self.users.by_telegram_id(self.store_id, telegram_id)
        locale = pick_locale(getattr(user, "locale", None))
        refused = TapResult(CallbackOutcome.ALREADY_DONE, locale)
        if user is None:
            return refused
        stored = await self.callbacks.peek(data)
        if stored is None:
            return refused
        payload = stored.payload
        notice = await self.notices.notice(self.store_id, str(payload.get("request_id")))
        if notice is None or notice.telegram_id != telegram_id:
            return refused
        outcome, stored = await self.callbacks.consume(data)
        if outcome is not CallbackOutcome.DONE or stored is None:
            return refused
        actor = OrderActor(self.store_id, user.id, frozenset({Actor.CUSTOMER}))
        try:
            await self.picking.answer(
                str(payload.get("order_id")),
                str(payload.get("request_id")),
                payload.get("decision") == APPROVE,
                actor,
            )
        except DomainError as error:
            raise TapRefused(locale, error) from error
        return TapResult(CallbackOutcome.DONE, locale)


def substitution_notify_handler(
    service: Callable[[Any], SubstitutionNotifier],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        request_id = payload.get("request_id")
        if not isinstance(request_id, str):
            return
        async with factory() as session:
            await service(session).notify(context.store_id, request_id)

    return handle
