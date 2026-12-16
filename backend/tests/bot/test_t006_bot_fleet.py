import logging
from datetime import UTC, datetime, timedelta

from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.methods import GetMe
from aiohttp.test_utils import TestClient, TestServer

from app.core.clock import FixedClock
from app.core.telegram.status import ERROR_REJECTED, STATE_ERROR, STATE_OK
from app.infra.telegram.fleet import BotFleet, ShopTarget, shop_webhook_secret
from app.infra.telegram.webhook import SECRET_HEADER, build_webhook_app, webhook_secret
from tests.bot.test_f409_webhook import KEY, PATH, TOKEN, recording_dispatcher, update_body

TOKEN_A = "111111111:AAFakeTokenForTestsOnly_aaaaaaaaaaa"
TOKEN_A2 = "111111111:AAFakeTokenForTestsOnly_aaaaaaaaaab"
TOKEN_B = "222222222:AAFakeTokenForTestsOnly_bbbbbbbbbbb"
BAD = "333333333:AAFakeTokenForTestsOnly_rejectedxxx"
NOW = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)


class FakeSession:
    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class FakeUser:
    username = "shop_bot"


class FakeBot:
    def __init__(self, token: str, log: list) -> None:
        self.token = token
        self.log = log
        self.session = FakeSession()

    async def get_me(self) -> FakeUser:
        self.log.append(("get_me", self.token))
        if self.token == BAD:
            raise TelegramUnauthorizedError(GetMe(), "Unauthorized")
        return FakeUser()

    async def set_webhook(self, url: str, **kwargs) -> bool:
        self.log.append(("set_webhook", self.token, url, kwargs["secret_token"]))
        return True

    async def delete_webhook(self, **kwargs) -> bool:
        self.log.append(("delete_webhook", self.token))
        return True


class World:
    def __init__(self) -> None:
        self.targets: list[ShopTarget] = []
        self.log: list = []
        self.status: dict = {}
        self.seen: list[tuple[str, str]] = []
        self.clock = FixedClock(NOW)
        self.fleet = BotFleet(
            self.load, self.bot, self.dispatcher, KEY, self.clock, self.save, self.clear
        )

    async def load(self) -> list[ShopTarget]:
        return list(self.targets)

    def bot(self, token: str) -> FakeBot:
        return FakeBot(token, self.log)

    def dispatcher(self, store_id: str, bot: FakeBot):
        dispatcher = recording_dispatcher()[0]

        class Bound:
            def resolve_used_update_types(self) -> list[str]:
                return dispatcher.resolve_used_update_types()

            async def feed_webhook_update(inner, used_bot, update) -> None:
                self.seen.append((store_id, used_bot.token))

        return Bound()

    async def save(self, status) -> None:
        self.status[status.store_id] = status

    async def clear(self, store_id: str) -> None:
        self.status.pop(store_id, None)

    def calls(self, name: str) -> list:
        return [entry for entry in self.log if entry[0] == name]


def shop(store_id: str, token: str) -> ShopTarget:
    return ShopTarget(store_id, f"shop-{store_id}", f"shop-{store_id}.example.uz", token)


async def test_sync_registers_a_shop_with_its_own_url_and_secret() -> None:
    world = World()
    world.targets = [shop("a", TOKEN_A), shop("b", TOKEN_B)]
    await world.fleet.sync()
    hooks = world.calls("set_webhook")
    assert hooks[0] == (
        "set_webhook",
        TOKEN_A,
        "https://shop-a.example.uz/telegram/webhook/shop-a",
        shop_webhook_secret(KEY, "a"),
    )
    assert hooks[1][3] == shop_webhook_secret(KEY, "b")
    assert hooks[0][3] != hooks[1][3] != webhook_secret(KEY)
    assert world.status["a"].state == STATE_OK
    assert world.status["a"].bot_username == "shop_bot"


async def test_sync_does_nothing_when_no_shop_is_listed_and_is_idempotent() -> None:
    world = World()
    await world.fleet.sync()
    assert world.log == []
    world.targets = [shop("a", TOKEN_A)]
    await world.fleet.sync()
    await world.fleet.sync()
    assert len(world.calls("set_webhook")) == 1


async def test_token_change_closes_the_old_bot_and_registers_the_new_one() -> None:
    world = World()
    world.targets = [shop("a", TOKEN_A)]
    await world.fleet.sync()
    old = world.fleet.bots["a"].bot
    world.targets = [shop("a", TOKEN_A2)]
    await world.fleet.sync()
    assert old.session.closed
    assert world.fleet.bots["a"].bot.token == TOKEN_A2
    assert [entry[1] for entry in world.calls("set_webhook")] == [TOKEN_A, TOKEN_A2]


async def test_cleared_token_deletes_the_webhook_and_removes_the_bot() -> None:
    world = World()
    world.targets = [shop("a", TOKEN_A)]
    await world.fleet.sync()
    old = world.fleet.bots["a"].bot
    world.targets = []
    await world.fleet.sync()
    assert world.calls("delete_webhook") == [("delete_webhook", TOKEN_A)]
    assert old.session.closed
    assert world.fleet.bots == {}
    assert "a" not in world.status


async def test_rejected_token_is_skipped_logged_once_and_backs_off(caplog) -> None:
    world = World()
    world.targets = [shop("bad", BAD), shop("a", TOKEN_A)]
    with caplog.at_level(logging.WARNING, logger="app.bot"):
        await world.fleet.sync()
        await world.fleet.sync()
    assert "a" in world.fleet.bots
    assert "bad" not in world.fleet.bots
    assert world.status["bad"].state == STATE_ERROR
    assert world.status["bad"].last_error == ERROR_REJECTED
    assert len(world.calls("get_me")) == 2
    warnings = [r.getMessage() for r in caplog.records if "shop-bad" in r.getMessage()]
    assert len(warnings) == 1
    assert BAD not in caplog.text
    assert BAD not in str(world.status["bad"])
    world.clock.at = NOW + timedelta(seconds=61)
    await world.fleet.sync()
    assert len(world.calls("get_me")) == 3
    world.clock.at = NOW + timedelta(seconds=122)
    await world.fleet.sync()
    assert len(world.calls("get_me")) == 3


async def fleet_client(world: World) -> tuple[TestClient, list[str]]:
    dispatcher, legacy_seen = recording_dispatcher()
    from aiogram import Bot

    application = build_webhook_app(
        dispatcher,
        Bot(TOKEN),
        PATH,
        webhook_secret(KEY),
        handle_in_background=False,
        fleet=world.fleet,
    )
    client = TestClient(TestServer(application))
    await client.start_server()
    return client, legacy_seen


async def post(client: TestClient, path: str, secret: str) -> int:
    response = await client.post(
        path,
        data=update_body("salom"),
        headers={SECRET_HEADER: secret, "Content-Type": "application/json"},
    )
    return response.status


async def test_webhook_requests_are_routed_by_slug_and_secret() -> None:
    world = World()
    world.targets = [shop("a", TOKEN_A), shop("b", TOKEN_B)]
    await world.fleet.sync()
    client, legacy_seen = await fleet_client(world)
    try:
        secret_a = shop_webhook_secret(KEY, "a")
        secret_b = shop_webhook_secret(KEY, "b")
        assert await post(client, "/telegram/webhook/shop-a", secret_a) == 200
        assert world.seen == [("a", TOKEN_A)]
        assert await post(client, "/telegram/webhook/shop-a", "wrong") == 403
        assert await post(client, "/telegram/webhook/shop-a", secret_b) == 403
        assert await post(client, "/telegram/webhook/shop-a", webhook_secret(KEY)) == 403
        assert await post(client, "/telegram/webhook/nobody", secret_a) == 404
        assert world.seen == [("a", TOKEN_A)]
        assert await post(client, PATH, webhook_secret(KEY)) == 200
        assert legacy_seen == ["salom"]
        assert await post(client, PATH, secret_a) == 401
        assert world.seen == [("a", TOKEN_A)]
    finally:
        await client.close()
