from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Any, Protocol

from app.core.delivery.couriers import DeliveryService, DeliveryStatus, DeliveryView, ProblemReason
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

COURIER_ACTION = "crr"
PICKED_UP = "picked_up"
DELIVERED = "delivered"
PROBLEM_MENU = "problem_menu"
PROBLEM = "problem"
BACK = "back"
# AI-CONTEXT: courier taps are checked by delivery state and owner; no 24 h limit.
COURIER_CALLBACK_TTL = timedelta(days=30)

TAP_DONE = "courier_done"
TAP_ALREADY = "courier_already_done"
TAP_EXPIRED = "courier_expired"

FINAL_OUTCOMES = {
    DeliveryStatus.DELIVERED.value: "outcome_delivered",
    DeliveryStatus.FAILED.value: "outcome_failed",
    DeliveryStatus.CANCELLED.value: "outcome_cancelled",
    DeliveryStatus.REASSIGNED.value: "outcome_reassigned",
}


@dataclass(frozen=True)
class CourierChat:
    user_id: str
    telegram_id: int | None
    locale: str | None


@dataclass(frozen=True)
class CardMessage:
    chat_id: int
    message_id: int


class CourierCardRepo(Protocol):
    async def lock(self, store_id: str, delivery_id: str) -> None: ...

    async def courier_chat(self, store_id: str, user_id: str) -> CourierChat | None: ...

    async def courier_by_telegram(self, store_id: str, telegram_id: int) -> CourierChat | None: ...

    async def message(self, store_id: str, delivery_id: str) -> CardMessage | None: ...

    async def set_message(
        self, store_id: str, delivery_id: str, chat_id: int, message_id: int
    ) -> None: ...


class Sent(StrEnum):
    SENT = "sent"
    EDITED = "edited"
    SKIPPED = "skipped"


def address_line(address: dict[str, Any]) -> str:
    parts = [address.get("landmark"), address.get("street"), address.get("house")]
    return ", ".join(str(p).strip() for p in parts if p and str(p).strip()) or "-"


def first_name(name: str | None) -> str:
    return name.split()[0] if name and name.split() else "-"


def pin_of(address: dict[str, Any]) -> tuple[float, float] | None:
    try:
        return float(address["lat"]), float(address["lng"])
    except (KeyError, TypeError, ValueError):
        return None


@dataclass
class CourierCards:
    repo: CourierCardRepo
    settings: SettingsService
    callbacks: CallbackService

    async def text(self, name: str, locale: str, store_id: str) -> str:
        key = f"courier.{name}_{locale}"
        if key not in REGISTRY:
            return ""
        return str(await self.settings.get(key, store_id) or "")

    async def card_text(self, view: DeliveryView, locale: str) -> str:
        store_id = view.delivery.store_id
        amount = view.amount_to_collect
        if amount > 0:
            amount_text = render(
                await self.text("collect", locale, store_id), {"amount": format_total(amount)}
            )
        else:
            amount_text = await self.text("paid", locale, store_id)
        order = view.order
        return render(
            await self.text("card", locale, store_id),
            {
                "number": str(order.number),
                "name": first_name(view.customer.name),
                "phone": str(order.address.get("phone") or view.customer.phone or "-"),
                "address": address_line(order.address),
                "bags": str(order.bag_count or "-"),
                "amount": amount_text,
            },
        )

    async def outcome_text(self, view: DeliveryView, locale: str) -> str:
        name = FINAL_OUTCOMES[view.delivery.status]
        return render(
            await self.text(name, locale, view.delivery.store_id),
            {"number": str(view.order.number)},
        )

    async def button(self, view: DeliveryView, locale: str, label: str, payload: dict) -> Button:
        data = await self.callbacks.issue(
            COURIER_ACTION, {"delivery_id": view.delivery.id, **payload}, COURIER_CALLBACK_TTL
        )
        return Button(await self.text(label, locale, view.delivery.store_id), callback=data)

    async def keyboard(self, view: DeliveryView, locale: str) -> Keyboard | None:
        status = view.delivery.status
        if status == DeliveryStatus.ASSIGNED.value:
            row = (await self.button(view, locale, "button_picked_up", {"op": PICKED_UP}),)
            return Keyboard((row,), inline=True)
        if status == DeliveryStatus.PICKED_UP.value:
            row = (
                await self.button(view, locale, "button_delivered", {"op": DELIVERED}),
                await self.button(view, locale, "button_problem", {"op": PROBLEM_MENU}),
            )
            return Keyboard((row,), inline=True)
        return None

    async def reasons(self, view: DeliveryView, locale: str) -> Keyboard:
        rows = []
        for reason in ProblemReason:
            button = await self.button(
                view, locale, f"reason_{reason.value}", {"op": PROBLEM, "reason": reason.value}
            )
            rows.append((button,))
        rows.append((await self.button(view, locale, "button_back", {"op": BACK}),))
        return Keyboard(tuple(rows), inline=True)


@dataclass
class CourierCardNotifier:
    cards: CourierCards
    deliveries: DeliveryService
    messenger: Messenger

    async def notify(self, store_id: str, delivery_id: str) -> Sent:
        await self.cards.repo.lock(store_id, delivery_id)
        delivery = await self.deliveries.repo.get(store_id, delivery_id)
        if delivery is None or delivery.courier_id is None:
            return Sent.SKIPPED
        chat = await self.cards.repo.courier_chat(store_id, delivery.courier_id)
        if chat is None or chat.telegram_id is None:
            return Sent.SKIPPED
        view = await self.deliveries.view(delivery)
        locale = pick_locale(chat.locale)
        message = await self.cards.repo.message(store_id, delivery_id)
        if delivery.status in FINAL_OUTCOMES:
            if message is None:
                return Sent.SKIPPED
            return await self.edit(message, await self.outcome_text(view, locale), None)
        text = await self.cards.card_text(view, locale)
        keyboard = await self.cards.keyboard(view, locale)
        if message is not None:
            if delivery.status == DeliveryStatus.ASSIGNED.value:
                return Sent.SKIPPED
            return await self.edit(message, text, keyboard)
        pin = pin_of(view.order.address)
        try:
            if pin is not None:
                await self.messenger.send_location(chat.telegram_id, *pin)
        except MessageRejected:
            pass
        except RecipientUnreachable:
            return Sent.SKIPPED
        try:
            message_id = await self.messenger.send(chat.telegram_id, text, keyboard)
        except (RecipientUnreachable, MessageRejected):
            return Sent.SKIPPED
        if message_id is not None:
            await self.cards.repo.set_message(store_id, delivery_id, chat.telegram_id, message_id)
        return Sent.SENT

    async def outcome_text(self, view: DeliveryView, locale: str) -> str:
        return await self.cards.outcome_text(view, locale)

    async def edit(self, message: CardMessage, text: str, keyboard: Keyboard | None) -> Sent:
        try:
            await self.messenger.edit(message.chat_id, message.message_id, text, keyboard)
        except (RecipientUnreachable, MessageRejected):
            return Sent.SKIPPED
        return Sent.EDITED


@dataclass(frozen=True)
class CardEdit:
    chat_id: int
    message_id: int
    text: str
    keyboard: Keyboard


@dataclass(frozen=True)
class CourierTapResult:
    outcome: CallbackOutcome
    locale: str
    edit: CardEdit | None = None

    @property
    def key(self) -> str:
        if self.outcome is CallbackOutcome.EXPIRED:
            return TAP_EXPIRED
        return TAP_DONE if self.outcome is CallbackOutcome.DONE else TAP_ALREADY


class CourierTapRefused(Exception):
    def __init__(self, locale: str, error: DomainError) -> None:
        super().__init__(error.code)
        self.locale = locale
        self.error = error


@dataclass
class CourierTapService:
    cards: CourierCards
    deliveries: DeliveryService
    store_id: str

    async def tap(self, telegram_id: int, data: str) -> CourierTapResult:
        courier = await self.cards.repo.courier_by_telegram(self.store_id, telegram_id)
        locale = pick_locale(courier.locale if courier else None)
        refused = CourierTapResult(CallbackOutcome.ALREADY_DONE, locale)
        if courier is None:
            return refused
        expired = CourierTapResult(CallbackOutcome.EXPIRED, locale)
        stored = await self.cards.callbacks.peek(data)
        if stored is None:
            return expired
        delivery_id = str(stored.payload.get("delivery_id"))
        delivery = await self.deliveries.repo.get(self.store_id, delivery_id)
        if delivery is None or delivery.courier_id != courier.user_id:
            return refused
        outcome, stored = await self.cards.callbacks.consume(data)
        if outcome is CallbackOutcome.EXPIRED:
            return expired
        if outcome is not CallbackOutcome.DONE or stored is None:
            return refused
        actor = OrderActor(self.store_id, courier.user_id, frozenset({Actor.COURIER}))
        op = stored.payload.get("op")
        try:
            if op == PICKED_UP:
                await self.deliveries.picked_up(delivery_id, actor)
            elif op == DELIVERED:
                await self.deliveries.delivered(delivery_id, None, actor)
            elif op == PROBLEM:
                await self.deliveries.problem(
                    delivery_id, str(stored.payload.get("reason")), None, actor
                )
            elif op == PROBLEM_MENU:
                return await self.problem_menu(delivery_id, locale, refused)
            elif op == BACK:
                return await self.problem_menu(delivery_id, locale, refused, back=True)
            else:
                return refused
        except DomainError as error:
            raise CourierTapRefused(locale, error) from error
        return CourierTapResult(CallbackOutcome.DONE, locale)

    async def problem_menu(
        self, delivery_id: str, locale: str, refused: CourierTapResult, back: bool = False
    ) -> CourierTapResult:
        delivery = await self.deliveries.repo.get(self.store_id, delivery_id)
        message = await self.cards.repo.message(self.store_id, delivery_id)
        if delivery is None or delivery.status != DeliveryStatus.PICKED_UP.value or message is None:
            return refused
        view = await self.deliveries.view(delivery)
        keyboard = (
            await self.cards.keyboard(view, locale)
            if back
            else await self.cards.reasons(view, locale)
        )
        if keyboard is None:
            return refused
        edit = CardEdit(
            message.chat_id,
            message.message_id,
            await self.cards.card_text(view, locale),
            keyboard,
        )
        return CourierTapResult(CallbackOutcome.DONE, locale, edit)


def courier_card_handler(
    service: Callable[[Any, str], CourierCardNotifier],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        delivery_id = payload.get("delivery_id")
        if not isinstance(delivery_id, str):
            return
        async with factory() as session:
            await service(session, context.store_id).notify(context.store_id, delivery_id)

    return handle
