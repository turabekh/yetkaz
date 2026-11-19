from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol
from urllib.parse import quote, urlsplit, urlunsplit

from app.core.clock import Clock
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.messaging.ports import (
    Button,
    Keyboard,
    MessageRejected,
    Messenger,
    RecipientUnreachable,
)
from app.core.settings.entities import TEMPLATE_PLACEHOLDER, is_https_url, template_fields
from app.core.settings.registry import NOTIFY_TEMPLATES
from app.core.settings.service import SettingsService
from app.core.telegram.service import CallbackService

LOCALES = ("uz", "ru")
CANCEL_ACTION = "oc"
CONFIRMED = "confirmed"
TELEGRAM_TEXT_LIMIT = 4096


class NotificationStatus(StrEnum):
    SENT = "sent"
    SKIPPED = "skipped"
    FAILED = "failed"


class SkipReason(StrEnum):
    DISABLED = "disabled"
    NO_TEMPLATE = "no_template"
    NO_TELEGRAM = "no_telegram"
    EVENT_MISSING = "event_missing"
    EMPTY_TEXT = "empty_text"


@dataclass(frozen=True)
class NotifyTarget:
    event_id: str
    order_id: str
    event: str
    order_number: int
    order_total: int
    to_status: str
    note: str | None
    customer_id: str
    telegram_id: int | None
    locale: str


@dataclass(frozen=True)
class Notification:
    id: str
    store_id: str
    order_event_id: str | None
    user_id: str | None
    channel: str
    template_key: str | None
    text: str | None
    status: NotificationStatus
    error: str | None
    created_at: datetime
    sent_at: datetime | None


class NotificationRepo(Protocol):
    async def target(self, store_id: str, event_id: str) -> NotifyTarget | None: ...

    async def for_event(self, store_id: str, event_id: str) -> Notification | None: ...

    async def save(self, notification: Notification) -> None: ...

    async def for_order(self, store_id: str, order_id: str) -> list[Notification]: ...


def format_total(total: int) -> str:
    return f"{total:,}".replace(",", " ")


def render(template: str, values: dict[str, str]) -> str:
    if template_fields(template) is None:
        return template.strip()[:TELEGRAM_TEXT_LIMIT]

    def substitute(match: Any) -> str:
        token = match.group(0)
        if token == "{{":
            return "{"
        if token == "}}":
            return "}"
        return values.get(match.group(1), "")

    return TEMPLATE_PLACEHOLDER.sub(substitute, template).strip()[:TELEGRAM_TEXT_LIMIT]


def pick_locale(locale: str | None) -> str:
    return locale if locale in LOCALES else "uz"


def template_key(status: str, locale: str) -> str | None:
    return f"notify.{status}_{locale}" if status in NOTIFY_TEMPLATES else None


@dataclass
class NotificationService:
    repo: NotificationRepo
    settings: SettingsService
    messenger: Messenger
    clock: Clock
    callbacks: Callable[[str], CallbackService] | None = None

    async def record(
        self,
        store_id: str,
        event_id: str,
        target: NotifyTarget | None,
        status: NotificationStatus,
        key: str | None = None,
        text: str | None = None,
        error: str | None = None,
    ) -> Notification:
        now = self.clock.now()
        existing = await self.repo.for_event(store_id, event_id)
        notification = Notification(
            id=existing.id if existing else new_id(),
            store_id=store_id,
            order_event_id=event_id,
            user_id=target.customer_id if target else None,
            channel="telegram",
            template_key=key,
            text=text,
            status=status,
            error=error,
            created_at=existing.created_at if existing else now,
            sent_at=now if status is NotificationStatus.SENT else None,
        )
        await self.repo.save(notification)
        return notification

    async def notify(self, store_id: str, event_id: str) -> Notification:
        existing = await self.repo.for_event(store_id, event_id)
        if existing is not None and existing.status is NotificationStatus.SENT:
            return existing
        target = await self.repo.target(store_id, event_id)
        if target is None:
            return await self.record(
                store_id, event_id, None, NotificationStatus.SKIPPED, error=SkipReason.EVENT_MISSING
            )
        if not await self.settings.get("notify.enabled", store_id):
            return await self.skip(store_id, target, SkipReason.DISABLED)
        locale = pick_locale(target.locale)
        key = template_key(target.to_status, locale)
        if key is None:
            return await self.skip(store_id, target, SkipReason.NO_TEMPLATE)
        if target.telegram_id is None:
            return await self.skip(store_id, target, SkipReason.NO_TELEGRAM, key)
        text = render(
            await self.settings.get(key, store_id),
            {
                "number": str(target.order_number),
                "total": format_total(target.order_total),
                "status": str(
                    await self.settings.get(f"notify.word_{target.to_status}_{locale}", store_id)
                ),
                "reason": (target.note or "") if target.event == "cancel" else "",
                "shop": await self.shop_name(store_id),
            },
        )
        if not text:
            return await self.skip(store_id, target, SkipReason.EMPTY_TEXT, key)
        try:
            await self.messenger.send(
                target.telegram_id, text, await self.keyboard(store_id, target, locale)
            )
        except RecipientUnreachable as failure:
            return await self.record(
                store_id,
                event_id,
                target,
                NotificationStatus.FAILED,
                key,
                text,
                f"unreachable: {failure}"[:500],
            )
        except MessageRejected as failure:
            return await self.record(
                store_id,
                event_id,
                target,
                NotificationStatus.FAILED,
                key,
                text,
                f"rejected: {failure}"[:500],
            )
        return await self.record(store_id, event_id, target, NotificationStatus.SENT, key, text)

    async def skip(
        self, store_id: str, target: NotifyTarget, reason: SkipReason, key: str | None = None
    ) -> Notification:
        return await self.record(
            store_id, target.event_id, target, NotificationStatus.SKIPPED, key, error=reason
        )

    async def shop_name(self, store_id: str) -> str:
        return str(await self.settings.get("store.name", store_id) or "")

    async def keyboard(self, store_id: str, target: NotifyTarget, locale: str) -> Keyboard | None:
        rows: list[tuple[Button, ...]] = []
        url = order_page_url(
            str(await self.settings.get("telegram.webapp_url", store_id) or ""), target.order_id
        )
        label = str(await self.settings.get(f"notify.view_button_{locale}", store_id) or "")
        if url is not None and label.strip():
            rows.append((Button(label.strip(), webapp_url=url),))
        cancel = await self.cancel_button(store_id, target, locale)
        if cancel is not None:
            rows.append((cancel,))
        return Keyboard(tuple(rows), inline=True) if rows else None

    async def cancel_button(
        self, store_id: str, target: NotifyTarget, locale: str
    ) -> Button | None:
        if self.callbacks is None or target.to_status != CONFIRMED or target.telegram_id is None:
            return None
        label = str(await self.settings.get(f"notify.cancel_button_{locale}", store_id) or "")
        if not label.strip():
            return None
        data = await self.callbacks(store_id).issue(
            CANCEL_ACTION, {"order_id": target.order_id, "telegram_id": target.telegram_id}
        )
        return Button(label.strip(), callback=data)

    async def give_up(self, store_id: str, event_id: str, error: str) -> Notification | None:
        existing = await self.repo.for_event(store_id, event_id)
        if existing is not None:
            return existing
        target = await self.repo.target(store_id, event_id)
        return await self.record(
            store_id, event_id, target, NotificationStatus.FAILED, error=f"gave_up: {error}"[:500]
        )


def order_page_url(base: str, order_id: str) -> str | None:
    if not base or not is_https_url(base):
        return None
    parts = urlsplit(base)
    if parts.query or parts.fragment or "?" in base or "#" in base:
        return None
    path = f"{parts.path.rstrip('/')}/orders/{quote(order_id, safe='')}"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def order_notify_handler(
    service: Callable[[Any], NotificationService],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        event_id = payload.get("event_id")
        if not isinstance(event_id, str):
            return
        try:
            async with factory() as session:
                await service(session).notify(context.store_id, event_id)
        except Exception as failure:
            async with factory() as session:
                notifications = service(session)
                limit = await notifications.settings.get(
                    "system.job_max_attempts", context.store_id
                )
                if context.attempt >= limit:
                    await notifications.give_up(
                        context.store_id, event_id, str(failure) or type(failure).__name__
                    )
            raise

    return handle
