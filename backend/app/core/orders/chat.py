from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from app.core.accounts.entities import AccessClaims, Role
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.orders.errors import (
    ChatAudioInvalid,
    ChatAudioNotFound,
    ChatClosed,
    ChatDisabled,
    ChatForbidden,
    ChatTextInvalid,
    ChatTooMany,
    OrderNotFound,
)
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage
from app.core.voice.app_intake import MIME_EXTENSIONS, audio_matches, base_mime

CUSTOMER = "customer"
STORE = "store"
TEXT_MAX = 1000
VOICE_MIN_MS = 500
VOICE_MAX_MS = 60_000
CLIENT_ID_MAX = 64
RATE_WINDOW = timedelta(minutes=10)
UNREAD_ORDERS_LIMIT = 50
FINAL_STATUSES = frozenset({"delivered", "cancelled"})
ALL_ORDER_ROLES = frozenset({Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.PICKER})
COURIER_ROLES = frozenset({Role.COURIER})


@dataclass(frozen=True)
class ChatMessage:
    id: str
    store_id: str
    order_id: str
    sender: str
    sender_user_id: str
    kind: str
    body: str | None
    audio_key: str | None
    audio_mime: str | None
    audio_duration_ms: int | None
    client_id: str
    created_at: datetime
    read_at: datetime | None = None


@dataclass(frozen=True)
class ChatOrder:
    id: str
    number: int
    customer_id: str
    status: str
    status_changed_at: datetime | None


@dataclass(frozen=True)
class ChatThread:
    messages: list[ChatMessage]
    can_send: bool
    closed_reason: str | None
    store_phone: str | None


@dataclass(frozen=True)
class UnreadOrder:
    order_id: str
    order_number: int
    customer_name: str | None
    unread: int
    last_text: str | None
    last_at: datetime


@dataclass(frozen=True)
class StaffUnread:
    total: int
    orders: list[UnreadOrder]


class OrderChatRepo(Protocol):
    async def order(self, store_id: str, order_id: str) -> ChatOrder | None: ...

    async def courier_has(self, store_id: str, order_id: str, courier_id: str) -> bool: ...

    async def messages(self, store_id: str, order_id: str) -> list[ChatMessage]: ...

    async def mark_read(self, store_id: str, order_id: str, sender: str, at: datetime) -> None: ...

    async def get(self, store_id: str, order_id: str, message_id: str) -> ChatMessage | None: ...

    async def find(
        self, order_id: str, sender_user_id: str, client_id: str
    ) -> ChatMessage | None: ...

    async def count_since(self, order_id: str, sender_user_id: str, since: datetime) -> int: ...

    async def add(self, message: ChatMessage) -> ChatMessage: ...

    async def customer_unread(
        self, store_id: str, customer_id: str, order_ids: list[str]
    ) -> dict[str, int]: ...

    async def staff_unread_total(self, store_id: str, courier_id: str | None) -> int: ...

    async def staff_unread_orders(
        self, store_id: str, courier_id: str | None, limit: int
    ) -> list[UnreadOrder]: ...


@dataclass
class OrderChatService:
    repo: OrderChatRepo
    settings: SettingsService
    clock: Clock
    on_sent: Callable[[ChatMessage], Awaitable[None]] | None = None
    storage: FileStorage | None = None

    async def send_voice(
        self,
        store_id: str,
        customer_id: str,
        order_id: str,
        data: bytes,
        mime: str,
        duration_ms: int,
        client_id: str,
    ) -> ChatMessage:
        order = await self.customer_order(store_id, customer_id, order_id)
        return await self.store_voice(
            order, store_id, CUSTOMER, customer_id, data, mime, duration_ms, client_id
        )

    async def staff_send_voice(
        self,
        store_id: str,
        actor: AccessClaims,
        order_id: str,
        data: bytes,
        mime: str,
        duration_ms: int,
        client_id: str,
    ) -> ChatMessage:
        order = await self.staff_order(store_id, actor, order_id)
        return await self.store_voice(
            order, store_id, STORE, actor.user_id, data, mime, duration_ms, client_id
        )

    async def store_voice(
        self,
        order: ChatOrder,
        store_id: str,
        sender: str,
        sender_user_id: str,
        data: bytes,
        mime: str,
        duration_ms: int,
        client_id: str,
    ) -> ChatMessage:
        await self.ensure_open(order, store_id)
        kind = base_mime(mime)
        max_bytes = int(await self.settings.get("voice.max_bytes", store_id))
        if (
            self.storage is None
            or kind not in MIME_EXTENSIONS
            or not data
            or len(data) > max_bytes
            or not VOICE_MIN_MS <= duration_ms <= VOICE_MAX_MS
            or not audio_matches(kind, data)
        ):
            raise ChatAudioInvalid()
        message_id = new_id()
        key = f"chat/{store_id}/{order.id}/{message_id}.{MIME_EXTENSIONS[kind]}"
        stored = await self.store(
            ChatMessage(
                id=message_id,
                store_id=store_id,
                order_id=order.id,
                sender=sender,
                sender_user_id=sender_user_id,
                kind="voice",
                body=None,
                audio_key=key,
                audio_mime=kind,
                audio_duration_ms=duration_ms,
                client_id=client_id,
                created_at=self.clock.now(),
            )
        )
        if stored.id == message_id:
            await self.storage.put(key, data, kind)
        return stored

    async def audio(
        self, store_id: str, customer_id: str, order_id: str, message_id: str
    ) -> tuple[bytes, str]:
        order = await self.customer_order(store_id, customer_id, order_id)
        return await self.load_audio(store_id, order, message_id)

    async def staff_audio(
        self, store_id: str, actor: AccessClaims, order_id: str, message_id: str
    ) -> tuple[bytes, str]:
        order = await self.staff_order(store_id, actor, order_id)
        return await self.load_audio(store_id, order, message_id)

    async def load_audio(
        self, store_id: str, order: ChatOrder, message_id: str
    ) -> tuple[bytes, str]:
        message = await self.repo.get(store_id, order.id, message_id)
        if message is None or message.audio_key is None or self.storage is None:
            raise ChatAudioNotFound()
        found = await self.storage.get(message.audio_key)
        if found is None:
            raise ChatAudioNotFound()
        return found[0], message.audio_mime or found[1]

    async def ensure_open(self, order: ChatOrder, store_id: str) -> None:
        reason = await self.closed_reason(order, store_id)
        if reason == "disabled":
            raise ChatDisabled()
        if reason == "closed":
            raise ChatClosed()

    async def store(self, message: ChatMessage) -> ChatMessage:
        existing = await self.repo.find(message.order_id, message.sender_user_id, message.client_id)
        if existing is not None:
            return existing
        limit = int(await self.settings.get("chat.max_per_10_minutes", message.store_id))
        since = message.created_at - RATE_WINDOW
        if await self.repo.count_since(message.order_id, message.sender_user_id, since) >= limit:
            raise ChatTooMany()
        stored = await self.repo.add(message)
        if stored.id == message.id and self.on_sent is not None:
            await self.on_sent(stored)
        return stored

    async def thread(
        self, store_id: str, customer_id: str, order_id: str, mark_read: bool = True
    ) -> ChatThread:
        order = await self.customer_order(store_id, customer_id, order_id)
        return await self.read(order, store_id, STORE if mark_read else None)

    async def send_text(
        self, store_id: str, customer_id: str, order_id: str, text: str, client_id: str
    ) -> ChatMessage:
        order = await self.customer_order(store_id, customer_id, order_id)
        return await self.store_text(order, store_id, CUSTOMER, customer_id, text, client_id)

    async def staff_thread(self, store_id: str, actor: AccessClaims, order_id: str) -> ChatThread:
        order = await self.staff_order(store_id, actor, order_id)
        return await self.read(order, store_id, CUSTOMER)

    async def staff_send_text(
        self, store_id: str, actor: AccessClaims, order_id: str, text: str, client_id: str
    ) -> ChatMessage:
        order = await self.staff_order(store_id, actor, order_id)
        return await self.store_text(order, store_id, STORE, actor.user_id, text, client_id)

    async def staff_unread(self, store_id: str, actor: AccessClaims) -> StaffUnread:
        courier_id = self.courier_scope(actor)
        total = await self.repo.staff_unread_total(store_id, courier_id)
        orders = await self.repo.staff_unread_orders(store_id, courier_id, UNREAD_ORDERS_LIMIT)
        return StaffUnread(total, orders)

    async def customer_unread(
        self, store_id: str, customer_id: str, order_ids: list[str]
    ) -> dict[str, int]:
        if not order_ids:
            return {}
        return await self.repo.customer_unread(store_id, customer_id, order_ids)

    def courier_scope(self, actor: AccessClaims) -> str | None:
        if actor.has_any(ALL_ORDER_ROLES):
            return None
        if actor.has_any(COURIER_ROLES):
            return actor.user_id
        raise ChatForbidden()

    async def customer_order(self, store_id: str, customer_id: str, order_id: str) -> ChatOrder:
        order = await self.repo.order(store_id, order_id)
        if order is None or order.customer_id != customer_id:
            raise OrderNotFound()
        return order

    async def staff_order(self, store_id: str, actor: AccessClaims, order_id: str) -> ChatOrder:
        courier_id = self.courier_scope(actor)
        order = await self.repo.order(store_id, order_id)
        if order is None:
            raise OrderNotFound()
        if courier_id is not None and not await self.repo.courier_has(
            store_id, order_id, courier_id
        ):
            raise OrderNotFound()
        return order

    async def closed_reason(self, order: ChatOrder, store_id: str) -> str | None:
        if not await self.settings.get("chat.enabled", store_id):
            return "disabled"
        if order.status in FINAL_STATUSES and order.status_changed_at is not None:
            hours = int(await self.settings.get("chat.closed_hours", store_id))
            if self.clock.now() > order.status_changed_at + timedelta(hours=hours):
                return "closed"
        return None

    async def read(self, order: ChatOrder, store_id: str, mark_sender: str | None) -> ChatThread:
        if mark_sender is not None:
            await self.repo.mark_read(store_id, order.id, mark_sender, self.clock.now())
        reason = await self.closed_reason(order, store_id)
        phone = await self.settings.get("store.phone", store_id)
        return ChatThread(
            messages=await self.repo.messages(store_id, order.id),
            can_send=reason is None,
            closed_reason=reason,
            store_phone=str(phone).strip() or None if phone else None,
        )

    async def store_text(
        self,
        order: ChatOrder,
        store_id: str,
        sender: str,
        sender_user_id: str,
        text: str,
        client_id: str,
    ) -> ChatMessage:
        await self.ensure_open(order, store_id)
        body = text.strip()
        if not 1 <= len(body) <= TEXT_MAX:
            raise ChatTextInvalid()
        message = ChatMessage(
            id=new_id(),
            store_id=store_id,
            order_id=order.id,
            sender=sender,
            sender_user_id=sender_user_id,
            kind="text",
            body=body,
            audio_key=None,
            audio_mime=None,
            audio_duration_ms=None,
            client_id=client_id,
            created_at=self.clock.now(),
        )
        return await self.store(message)
