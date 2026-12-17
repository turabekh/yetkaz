from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from app.core.settings.entities import SOURCE_ENVIRONMENT, SOURCE_NONE, SOURCE_SHOP

TOKEN_KEY = "telegram.bot_token"
SHOP_WEBHOOK_PREFIX = "/telegram/webhook"
STATE_OK = "ok"
STATE_PENDING = "pending"
STATE_ERROR = "error"
STATE_NOT_CONFIGURED = "not_configured"
ERROR_REJECTED = "Telegram rejected the token"
ERROR_UNREACHABLE = "Telegram could not be reached"
ERROR_FAILED = "The bot could not be connected"


@dataclass(frozen=True)
class BotStatus:
    store_id: str
    bot_username: str | None
    webhook_url: str | None
    state: str
    last_error: str | None
    checked_at: datetime


class BotStatusRepo(Protocol):
    async def get(self, store_id: str) -> BotStatus | None: ...

    async def save(self, status: BotStatus) -> None: ...

    async def delete(self, store_id: str) -> None: ...


def is_shop_webhook(url: str | None) -> bool:
    return f"{SHOP_WEBHOOK_PREFIX}/" in (url or "")


@dataclass(frozen=True)
class TelegramStatusView:
    token_set: bool
    source: str
    bot_username: str | None = None
    webhook: str = STATE_NOT_CONFIGURED
    webhook_url: str | None = None
    last_error: str | None = None
    checked_at: datetime | None = None


@dataclass
class TelegramStatusService:
    repo: BotStatusRepo
    settings: Any

    async def view(self, store_id: str) -> TelegramStatusView:
        setting = await self.settings.one(TOKEN_KEY, store_id)
        if not setting.is_set:
            return TelegramStatusView(False, SOURCE_NONE)
        source = SOURCE_ENVIRONMENT if setting.source == SOURCE_ENVIRONMENT else SOURCE_SHOP
        status = await self.repo.get(store_id)
        changed = setting.updated_at
        if (
            status is None
            or (changed is not None and changed > status.checked_at)
            or (source == SOURCE_ENVIRONMENT and is_shop_webhook(status.webhook_url))
        ):
            return TelegramStatusView(True, source, webhook=STATE_PENDING)
        return TelegramStatusView(
            True,
            source,
            status.bot_username,
            status.state,
            status.webhook_url,
            status.last_error,
            status.checked_at,
        )
