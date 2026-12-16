from datetime import UTC, datetime

from app.core.settings.entities import SOURCE_NONE, SOURCE_SHOP
from app.core.telegram.status import (
    ERROR_REJECTED,
    STATE_ERROR,
    STATE_PENDING,
    BotStatus,
    TelegramStatusService,
)

TOKEN = "111111111:AAFakeTokenForTestsOnly_aaaaaaaaaaa"
NOW = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)


class View:
    def __init__(self, is_set: bool, source: str, updated_at: datetime | None = None) -> None:
        self.is_set = is_set
        self.source = source
        self.updated_at = updated_at


class Settings:
    def __init__(self, view: View) -> None:
        self.view = view

    async def one(self, key: str, store_id: str) -> View:
        return self.view


class Repo:
    def __init__(self, status: BotStatus | None = None) -> None:
        self.status = status

    async def get(self, store_id: str) -> BotStatus | None:
        return self.status


async def test_status_without_a_token_is_not_configured() -> None:
    view = await TelegramStatusService(Repo(), Settings(View(False, SOURCE_NONE))).view("s1")
    assert (view.token_set, view.source, view.webhook) == (False, "none", "not_configured")


async def test_status_is_pending_until_the_bot_process_reports() -> None:
    view = await TelegramStatusService(Repo(), Settings(View(True, SOURCE_SHOP))).view("s1")
    assert (view.token_set, view.source, view.webhook) == (True, "shop", STATE_PENDING)


async def test_status_reports_a_rejected_token_without_leaking_it() -> None:
    status = BotStatus(
        "s1", None, "https://a.example.uz/telegram/webhook/a", STATE_ERROR, ERROR_REJECTED, NOW
    )
    view = await TelegramStatusService(Repo(status), Settings(View(True, SOURCE_SHOP))).view("s1")
    assert view.webhook == STATE_ERROR
    assert view.last_error == ERROR_REJECTED
    assert TOKEN not in str(view)


async def test_status_is_pending_again_after_the_token_changes() -> None:
    status = BotStatus("s1", "shop_bot", None, "ok", None, NOW)
    settings = Settings(View(True, SOURCE_SHOP, NOW.replace(hour=10)))
    view = await TelegramStatusService(Repo(status), settings).view("s1")
    assert view.webhook == STATE_PENDING
