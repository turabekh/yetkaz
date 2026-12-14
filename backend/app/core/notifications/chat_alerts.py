import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from app.core.accounts.entities import Role
from app.core.jobs.registry import ORDER_CHAT_ALERT
from app.core.messaging.ports import Button, Keyboard, Messenger
from app.core.notifications.service import order_page_url, pick_locale, render
from app.core.notifications.staff_alerts import (
    ADMIN_ALERT_ROLES,
    ALERT_ROLES,
    INCLUDE_ADMINS_KEY,
    StaffRecipient,
)
from app.core.settings.service import SettingsService

STAFF_ENABLED_KEY = "chat.staff_alert_enabled"
CUSTOMER_ENABLED_KEY = "chat.customer_alert_enabled"
CUSTOMER = "customer"
STORE = "store"
VOICE = "voice"
TEXT_LIMIT = 300
THROTTLE = timedelta(minutes=2)
VOICE_WORDS = {"uz": "ovozli xabar", "ru": "голосовое сообщение"}

logger = logging.getLogger("app.worker")


@dataclass(frozen=True)
class ChatAlertMessage:
    id: str
    order_id: str
    order_number: int
    sender: str
    kind: str
    body: str | None
    created_at: datetime
    read_at: datetime | None


class ChatAlertRepo(Protocol):
    async def message(self, store_id: str, message_id: str) -> ChatAlertMessage | None: ...

    async def unread_customer_message_between(
        self, store_id: str, order_id: str, since: datetime, before: ChatAlertMessage
    ) -> bool: ...

    async def recipients(self, store_id: str, roles: frozenset[Role]) -> list[StaffRecipient]: ...

    async def couriers(self, store_id: str, order_id: str) -> list[StaffRecipient]: ...

    async def customer(self, store_id: str, order_id: str) -> StaffRecipient | None: ...


def chat_alert_dedupe_key(message_id: str) -> str:
    return f"{ORDER_CHAT_ALERT}:{message_id}"


@dataclass
class ChatAlertService:
    repo: ChatAlertRepo
    settings: SettingsService
    messenger: Messenger

    async def alert(self, store_id: str, message_id: str) -> int:
        message = await self.repo.message(store_id, message_id)
        if message is None or message.read_at is not None:
            return 0
        if message.sender == CUSTOMER:
            return await self.alert_staff(store_id, message)
        if message.sender == STORE:
            return await self.alert_customer(store_id, message)
        return 0

    async def alert_staff(self, store_id: str, message: ChatAlertMessage) -> int:
        if not bool(await self.settings.get(STAFF_ENABLED_KEY, store_id)):
            return 0
        if await self.repo.unread_customer_message_between(
            store_id, message.order_id, message.created_at - THROTTLE, message
        ):
            return 0
        roles = ALERT_ROLES
        if bool(await self.settings.get(INCLUDE_ADMINS_KEY, store_id)):
            roles = roles | ADMIN_ALERT_ROLES
        recipients = [
            *await self.repo.recipients(store_id, roles),
            *await self.repo.couriers(store_id, message.order_id),
        ]
        sent = 0
        seen: set[int] = set()
        for recipient in recipients:
            if recipient.telegram_id in seen:
                continue
            seen.add(recipient.telegram_id)
            if await self.send(store_id, message, recipient, "chat.staff_alert", None):
                sent += 1
        return sent

    async def alert_customer(self, store_id: str, message: ChatAlertMessage) -> int:
        if not bool(await self.settings.get(CUSTOMER_ENABLED_KEY, store_id)):
            return 0
        customer = await self.repo.customer(store_id, message.order_id)
        if customer is None:
            return 0
        keyboard = await self.keyboard(store_id, message.order_id, pick_locale(customer.locale))
        sent = await self.send(store_id, message, customer, "chat.customer_alert", keyboard)
        return 1 if sent else 0

    async def send(
        self,
        store_id: str,
        message: ChatAlertMessage,
        recipient: StaffRecipient,
        key: str,
        keyboard: Keyboard | None,
    ) -> bool:
        locale = pick_locale(recipient.locale)
        template = str(await self.settings.get(f"{key}_{locale}", store_id) or "")
        body = VOICE_WORDS[locale] if message.kind == VOICE else (message.body or "")
        text = render(template, {"number": str(message.order_number), "text": body[:TEXT_LIMIT]})
        if not text:
            return False
        try:
            await self.messenger.send(recipient.telegram_id, text, keyboard)
        except Exception as failure:
            logger.warning(
                "chat alert failed message=%s user=%s error=%s",
                message.id,
                recipient.user_id,
                type(failure).__name__,
            )
            return False
        return True

    async def keyboard(self, store_id: str, order_id: str, locale: str) -> Keyboard | None:
        url = order_page_url(
            str(await self.settings.get("telegram.webapp_url", store_id) or ""), order_id
        )
        label = str(await self.settings.get(f"notify.view_button_{locale}", store_id) or "").strip()
        if url is None or not label:
            return None
        return Keyboard(((Button(label, webapp_url=url),),), inline=True)
