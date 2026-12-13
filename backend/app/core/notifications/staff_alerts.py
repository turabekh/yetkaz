import logging
from dataclasses import dataclass
from typing import Protocol

from app.core.accounts.entities import Role
from app.core.jobs.registry import ORDER_STAFF_ALERT
from app.core.messaging.ports import Messenger
from app.core.notifications.service import format_total, pick_locale, render
from app.core.settings.service import SettingsService

ENABLED_KEY = "orders.staff_alert_enabled"
INCLUDE_ADMINS_KEY = "orders.staff_alert_include_admins"
CONFIRMED = "confirmed"
ALERT_ROLES = frozenset({Role.OPERATOR, Role.PICKER})
ADMIN_ALERT_ROLES = frozenset({Role.OWNER, Role.ADMIN})

logger = logging.getLogger("app.worker")


@dataclass(frozen=True)
class StaffAlertOrder:
    number: int
    total: int
    status: str
    items: int


@dataclass(frozen=True)
class StaffRecipient:
    user_id: str
    telegram_id: int
    locale: str | None


class StaffAlertRepo(Protocol):
    async def order(self, store_id: str, order_id: str) -> StaffAlertOrder | None: ...

    async def recipients(self, store_id: str, roles: frozenset[Role]) -> list[StaffRecipient]: ...


def staff_alert_dedupe_key(order_id: str) -> str:
    return f"{ORDER_STAFF_ALERT}:{order_id}"


@dataclass
class StaffAlertService:
    repo: StaffAlertRepo
    settings: SettingsService
    messenger: Messenger

    async def alert(self, store_id: str, order_id: str) -> int:
        order = await self.repo.order(store_id, order_id)
        if order is None or order.status != CONFIRMED:
            return 0
        if not bool(await self.settings.get(ENABLED_KEY, store_id)):
            return 0
        roles = ALERT_ROLES
        if bool(await self.settings.get(INCLUDE_ADMINS_KEY, store_id)):
            roles = roles | ADMIN_ALERT_ROLES
        values = {
            "number": str(order.number),
            "total": format_total(order.total),
            "items": str(order.items),
        }
        sent = 0
        seen: set[int] = set()
        for recipient in await self.repo.recipients(store_id, roles):
            if recipient.telegram_id in seen:
                continue
            seen.add(recipient.telegram_id)
            locale = pick_locale(recipient.locale)
            template = str(await self.settings.get(f"orders.staff_alert_{locale}", store_id) or "")
            text = render(template, values)
            if not text:
                continue
            try:
                await self.messenger.send(recipient.telegram_id, text)
            except Exception as failure:
                logger.warning(
                    "staff alert failed order=%s user=%s error=%s",
                    order_id,
                    recipient.user_id,
                    type(failure).__name__,
                )
                continue
            sent += 1
        return sent
