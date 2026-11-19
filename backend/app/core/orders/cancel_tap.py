from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from app.core.errors import DomainError
from app.core.messaging.ports import Button, Keyboard
from app.core.notifications.service import CANCEL_ACTION, pick_locale
from app.core.orders.errors import OrderCannotCancel
from app.core.orders.machine import Actor, OrderStatus
from app.core.orders.status import OrderActor
from app.core.settings.service import SettingsService
from app.core.telegram.service import CallbackOutcome, CallbackService

CANCEL_YES = "ocy"
CANCEL_NO = "ocn"
CANCEL_ACTIONS = (CANCEL_ACTION, CANCEL_YES, CANCEL_NO)


class CancelStep(StrEnum):
    PROMPT = "prompt"
    CANCELLED = "cancelled"
    KEPT = "kept"
    TOO_LATE = "too_late"
    ALREADY_CANCELLED = "already_cancelled"
    REFUSED = "refused"


@dataclass(frozen=True)
class CancelTapResult:
    step: CancelStep
    locale: str
    number: int = 0
    phone: str = ""
    keyboard: Keyboard | None = None


class CancelTapRefused(Exception):
    def __init__(self, result: CancelTapResult) -> None:
        super().__init__(result.step.value)
        self.result = result


class TelegramCustomers(Protocol):
    async def by_telegram_id(self, store_id: str, telegram_id: int) -> Any: ...


class OrderReader(Protocol):
    async def get(self, store_id: str, order_id: str) -> Any: ...


class CustomerCanceller(Protocol):
    orders: Any

    async def customer_cancel(
        self, order_id: str, actor: OrderActor, reason: str | None = None
    ) -> Any: ...


@dataclass
class OrderCancelTapService:
    callbacks: CallbackService
    users: TelegramCustomers
    status: CustomerCanceller
    settings: SettingsService
    store_id: str

    async def phone(self) -> str:
        return str(await self.settings.get("store.phone", self.store_id) or "").strip()

    async def tap(self, telegram_id: int, data: str) -> CancelTapResult:
        user = await self.users.by_telegram_id(self.store_id, telegram_id)
        locale = pick_locale(getattr(user, "locale", None))
        refused = CancelTapResult(CancelStep.REFUSED, locale)
        if user is None:
            return refused
        stored = await self.callbacks.peek(data)
        if stored is None or stored.payload.get("telegram_id") != telegram_id:
            return refused
        order = await self.status.orders.get(self.store_id, str(stored.payload.get("order_id")))
        if order is None or order.customer_id != user.id:
            return refused
        if stored.action == CANCEL_ACTION:
            return await self.prompt(order, telegram_id, locale)
        outcome, _ = await self.callbacks.consume(data)
        if outcome is not CallbackOutcome.DONE:
            return refused
        if stored.action == CANCEL_NO:
            if order.status != OrderStatus.CONFIRMED.value:
                return await self.late(order, locale)
            return CancelTapResult(CancelStep.KEPT, locale, order.number)
        actor = OrderActor(self.store_id, user.id, frozenset({Actor.CUSTOMER}))
        try:
            await self.status.customer_cancel(order.id, actor)
        except OrderCannotCancel as error:
            raise CancelTapRefused(await self.late(order, locale)) from error
        except DomainError as error:
            raise CancelTapRefused(refused) from error
        return CancelTapResult(CancelStep.CANCELLED, locale, order.number)

    async def late(self, order: Any, locale: str) -> CancelTapResult:
        if order.status == OrderStatus.CANCELLED.value:
            return CancelTapResult(CancelStep.ALREADY_CANCELLED, locale, order.number)
        return CancelTapResult(CancelStep.TOO_LATE, locale, order.number, await self.phone())

    async def prompt(self, order: Any, telegram_id: int, locale: str) -> CancelTapResult:
        if order.status != OrderStatus.CONFIRMED.value:
            return await self.late(order, locale)
        payload = {"order_id": order.id, "telegram_id": telegram_id}
        row = []
        for action, key in ((CANCEL_YES, "yes"), (CANCEL_NO, "no")):
            label = str(
                await self.settings.get(f"notify.cancel_{key}_{locale}", self.store_id) or ""
            )
            row.append(Button(label.strip(), callback=await self.callbacks.issue(action, payload)))
        return CancelTapResult(
            CancelStep.PROMPT, locale, order.number, keyboard=Keyboard((tuple(row),), inline=True)
        )
