from datetime import timedelta

import pytest

from app.core.clock import FixedClock
from app.core.telegram.status import STATE_OK, TOKEN_KEY, BotStatus, TelegramStatusService
from app.infra.accounts import settings_service_factory
from app.infra.bot import build_fleet, shop_targets, status_writers
from app.infra.db.repos.telegram import SqlBotStatusRepo
from tests.bot.test_t006_bot_fleet import BAD, KEY, FakeBot, FakeUser
from tests.integration.test_f108_stock_adjustments_db import committed

__all__ = ["committed"]

PLATFORM = "111111111:AAFakeTokenForTestsOnly_aaaaaaaaaaa"
OWN = "222222222:AAFakeTokenForTestsOnly_bbbbbbbbbbb"
MAIN_URL = "https://main.example.uz/telegram/webhook"


class MainShop:
    def __init__(self, unit_of_work, store_id: str) -> None:
        self.unit_of_work = unit_of_work
        self.store_id = store_id
        self.clock = FixedClock()
        self.save, self.clear = status_writers(unit_of_work)
        self.reports = 0
        self.targets = shop_targets(
            unit_of_work, self.clock, store_id, PLATFORM, MAIN_URL, self.report
        )

    async def report(self) -> None:
        self.reports += 1
        await self.save(
            BotStatus(self.store_id, "platform_bot", MAIN_URL, STATE_OK, None, self.clock.now())
        )

    async def set_token(self, token: str) -> None:
        self.clock.at = self.clock.now() + timedelta(seconds=10)
        async with self.unit_of_work() as session:
            await settings_service_factory(self.clock)(session).set(TOKEN_KEY, token, self.store_id)

    async def own_targets(self) -> list:
        return [item for item in await self.targets() if item.store_id == self.store_id]

    async def shown(self):
        async with self.unit_of_work() as session:
            settings = settings_service_factory(self.clock)(session)
            return await TelegramStatusService(SqlBotStatusRepo(session), settings).view(
                self.store_id
            )


@pytest.fixture
async def shop(committed, env_shop: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", PLATFORM)
    main = MainShop(committed[0], env_shop)
    yield main
    await main.clear(env_shop)


async def test_main_shop_with_its_own_token_is_registered_on_the_main_host(shop) -> None:
    await shop.set_token(OWN)
    (target,) = await shop.own_targets()
    assert (target.token, target.host) == (OWN, "main.example.uz")
    assert target.slug
    assert shop.reports == 0


async def test_main_shop_on_the_platform_token_is_not_registered_twice(shop) -> None:
    assert await shop.own_targets() == []
    assert await shop.own_targets() == []
    assert shop.reports == 1
    assert (await shop.shown()).webhook == STATE_OK


async def test_entering_the_platform_token_by_hand_does_not_stay_pending(shop) -> None:
    await shop.own_targets()
    await shop.set_token(PLATFORM)
    assert (await shop.shown()).webhook == "pending"
    assert await shop.own_targets() == []
    assert (await shop.shown()).webhook == STATE_OK


class PlatformBot:
    token = PLATFORM

    async def me(self) -> FakeUser:
        user = FakeUser()
        user.username = "platform_bot"
        return user


@pytest.fixture
def live(shop, monkeypatch: pytest.MonkeyPatch):
    log: list = []
    monkeypatch.setattr("app.infra.bot.Bot", lambda token: FakeBot(token, log))
    fleet = build_fleet(shop.unit_of_work, shop.clock, shop.store_id, KEY, PlatformBot(), MAIN_URL)
    return fleet, log


async def test_own_bot_is_connected_then_disconnected_back_to_the_platform_bot(shop, live) -> None:
    fleet, log = live
    await shop.set_token(OWN)
    assert (await shop.shown()).webhook == "pending"
    await fleet.sync()
    shown = await shop.shown()
    assert (shown.webhook, shown.bot_username) == (STATE_OK, "shop_bot")
    (hook,) = [entry for entry in log if entry[0] == "set_webhook"]
    assert hook[1] == OWN
    assert hook[2].startswith(MAIN_URL + "/")

    await shop.set_token("")
    shown = await shop.shown()
    assert (shown.webhook, shown.bot_username) == ("pending", None)
    await fleet.sync()
    assert ("delete_webhook", OWN) in log
    await fleet.sync()
    shown = await shop.shown()
    assert (shown.webhook, shown.bot_username) == (STATE_OK, "platform_bot")


async def test_saving_the_same_token_again_is_confirmed_without_reconnecting(shop, live) -> None:
    fleet, log = live
    await shop.set_token(OWN)
    await fleet.sync()
    await shop.set_token(OWN)
    assert (await shop.shown()).webhook == "pending"
    await fleet.sync()
    assert (await shop.shown()).webhook == STATE_OK
    assert len([entry for entry in log if entry[0] == "set_webhook"]) == 1


async def test_saving_a_rejected_token_again_is_retried_at_once(shop, live) -> None:
    fleet, log = live
    await shop.set_token(BAD)
    await fleet.sync()
    await fleet.sync()
    assert len([entry for entry in log if entry[0] == "get_me"]) == 1
    await shop.set_token(BAD)
    await fleet.sync()
    assert len([entry for entry in log if entry[0] == "get_me"]) == 2
    assert (await shop.shown()).webhook == "error"


async def test_rejected_own_token_removed_returns_to_the_platform_bot(shop, live) -> None:
    fleet, _ = live
    await shop.set_token(BAD)
    await fleet.sync()
    await shop.set_token("")
    assert (await shop.shown()).webhook == "pending"
    await fleet.sync()
    await fleet.sync()
    assert (await shop.shown()).bot_username == "platform_bot"
