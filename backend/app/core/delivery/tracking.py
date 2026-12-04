from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from app.core.delivery.yandex import YANDEX
from app.core.inventory.ports import SettingsReader
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.messaging.ports import (
    Button,
    Keyboard,
    MessageRejected,
    Messenger,
    RecipientUnreachable,
)
from app.core.notifications.service import order_page_url, pick_locale, render

ACTIVE_STATUSES = frozenset({"assigned", "picked_up"})


class TrackingOutcome(StrEnum):
    SENT = "sent"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True)
class TrackingTarget:
    delivery_id: str
    order_id: str
    order_number: int
    provider: str
    status: str
    tracking_url: str | None
    notified_url: str | None
    telegram_id: int | None
    locale: str | None


class TrackingRepo(Protocol):
    async def target(self, store_id: str, delivery_id: str) -> TrackingTarget | None: ...

    async def mark_notified(self, store_id: str, delivery_id: str, url: str) -> None: ...


@dataclass
class TrackingNotifier:
    repo: TrackingRepo
    settings: SettingsReader
    messenger: Messenger

    async def notify(self, store_id: str, delivery_id: str, url: str) -> TrackingOutcome:
        target = await self.repo.target(store_id, delivery_id)
        if (
            target is None
            or target.provider != YANDEX
            or target.status not in ACTIVE_STATUSES
            or target.tracking_url != url
            or target.notified_url == url
        ):
            return TrackingOutcome.SKIPPED
        if not await self.settings.get("notify.enabled", store_id) or target.telegram_id is None:
            return TrackingOutcome.SKIPPED
        locale = pick_locale(target.locale)
        template = str(await self.settings.get(f"notify.yandex_tracking_{locale}", store_id) or "")
        text = render(template, {"number": str(target.order_number), "url": url})
        if not text:
            return TrackingOutcome.SKIPPED
        try:
            await self.messenger.send(
                target.telegram_id, text, await self.keyboard(store_id, target, locale)
            )
        except (RecipientUnreachable, MessageRejected):
            await self.repo.mark_notified(store_id, delivery_id, url)
            return TrackingOutcome.FAILED
        await self.repo.mark_notified(store_id, delivery_id, url)
        return TrackingOutcome.SENT

    async def keyboard(self, store_id: str, target: TrackingTarget, locale: str) -> Keyboard | None:
        base = str(await self.settings.get("telegram.webapp_url", store_id) or "")
        page = order_page_url(base, target.order_id)
        label = str(await self.settings.get(f"notify.view_button_{locale}", store_id) or "")
        if page is None or not label.strip():
            return None
        return Keyboard(((Button(label.strip(), webapp_url=page),),), inline=True)


def tracking_handler(
    service: Callable[[Any], TrackingNotifier],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        delivery_id = payload.get("delivery_id")
        url = payload.get("tracking_url")
        if not isinstance(delivery_id, str) or not isinstance(url, str):
            return
        async with factory() as session:
            await service(session).notify(context.store_id, delivery_id, url)

    return handle
