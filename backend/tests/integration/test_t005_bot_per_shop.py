from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from aiogram import Bot
from sqlalchemy import select

from app.bot.dispatcher import build_dispatcher
from app.core.accounts.entities import Role
from app.core.accounts.errors import TelegramLinkInvalid
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.messaging.fakes import FakeMessenger
from app.core.telegram.entities import StoredCallback
from app.core.telegram.service import CallbackOutcome, CallbackService
from app.core.tenancy.links import default_webapp_url
from app.infra.accounts import settings_service_factory, telegram_link_service_factory
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.bot import bot_services, link_scope
from app.infra.db.models import StoreRow, TelegramChatRow, UserRow
from app.infra.db.repos.telegram import SqlCallbackRepo
from app.infra.messaging import MessengerPool
from app.infra.worker import per_shop
from tests.bot.builders import NOW, text_update
from tests.integration.conftest import HOST_B
from tests.integration.test_f007_auth_api import add_user

ALI = 7001
TOKEN_A = "111111:AAAA"
TOKEN_B = "222222:BBBB"


@pytest.fixture
async def store_id(db_session) -> str:
    shop = new_id()
    db_session.add(StoreRow(id=shop, name="Shop A", slug=f"a-{shop[-8:]}"))
    await db_session.flush()
    return shop


def unit_of_work_on(session: Any) -> Any:
    @asynccontextmanager
    async def scope() -> AsyncIterator[Any]:
        yield session

    return scope


async def test_same_telegram_user_gets_one_chat_per_shop(db_session, store_id, store_b) -> None:
    clock = FixedClock(NOW)
    bot = Bot("123456:TEST")
    outboxes = {}
    for shop in (store_id, store_b):
        messenger = FakeMessenger()
        outboxes[shop] = messenger
        services = bot_services(unit_of_work_on(db_session), messenger, clock, store_id=shop)
        dispatcher = build_dispatcher(services, shop)
        assert dispatcher["store_id"] == shop
        await dispatcher.feed_update(bot, text_update(ALI, "/start"))

    rows = (
        await db_session.scalars(select(TelegramChatRow).where(TelegramChatRow.telegram_id == ALI))
    ).all()
    assert sorted(row.store_id for row in rows) == sorted([store_id, store_b])
    assert all(outboxes[shop].sent() for shop in outboxes)


async def test_link_code_from_one_shop_is_refused_by_another_shops_bot(
    db_session, store_id, store_b
) -> None:
    clock = FixedClock(NOW)
    await add_user(db_session, store_id, "zara", [Role.OWNER])
    zara = await db_session.scalar(
        select(UserRow).where(UserRow.store_id == store_id, UserRow.username == "zara")
    )
    throttle = InMemoryLoginThrottle()
    issued = await telegram_link_service_factory(clock, throttle)(db_session).issue_code(zara.id)

    async with link_scope(unit_of_work_on(db_session), clock, throttle, store_b)() as links:
        with pytest.raises(TelegramLinkInvalid):
            await links.link_by_code(ALI, issued.code)
    await db_session.refresh(zara)
    assert zara.telegram_id is None

    async with link_scope(unit_of_work_on(db_session), clock, throttle, store_id)() as links:
        linked = await links.link_by_code(ALI, issued.code)
    assert linked.telegram_id == ALI


async def test_callback_issued_in_one_shop_is_refused_in_another(
    db_session, store_id, store_b
) -> None:
    clock = FixedClock(NOW)
    repo = SqlCallbackRepo(db_session)
    await repo.add(
        StoredCallback("cbshopa1", store_id, "courier", {}, NOW + timedelta(hours=1), None)
    )

    outcome, stored = await CallbackService(repo, clock, store_b).consume("courier:cbshopa1")
    assert (outcome, stored) == (CallbackOutcome.EXPIRED, None)
    assert await repo.mark_used(store_b, "cbshopa1", NOW) is False

    outcome, stored = await CallbackService(repo, clock, store_id).consume("courier:cbshopa1")
    assert outcome == CallbackOutcome.DONE


async def test_jobs_send_through_the_messenger_of_the_jobs_shop() -> None:
    tokens = {"a": TOKEN_A, "b": TOKEN_B, "c": ""}
    built: dict[str, FakeMessenger] = {}

    async def token_of(store_id: str) -> str:
        return tokens[store_id]

    def build(token: str) -> FakeMessenger:
        built[token] = FakeMessenger()
        return built[token]

    pool = MessengerPool(token_of, build)

    def job(messenger: Any) -> Any:
        async def handle(payload: dict[str, Any], context: Any) -> None:
            await messenger.send(payload["chat"], "order ready")

        return handle

    handler = per_shop(pool, job)
    await handler({"chat": 1}, SimpleNamespace(store_id="b"))
    await handler({"chat": 2}, SimpleNamespace(store_id="c"))

    assert [m.chat_id for m in built[TOKEN_B].sent()] == [1]
    assert TOKEN_A not in built
    assert [m.chat_id for m in built[""].sent()] == [2]
    assert await pool.for_store("b") is built[TOKEN_B]

    tokens["b"] = "333333:CCCC"
    assert await pool.for_store("b") is built["333333:CCCC"]
    assert TOKEN_B not in pool.by_token


class FakeHosts:
    def __init__(self, slug: str | None, host: str | None) -> None:
        self.slug = slug
        self.host = host

    async def slug_of(self, store_id: str) -> str | None:
        return self.slug

    async def first_host(self, store_id: str) -> str | None:
        return self.host


@pytest.mark.parametrize(
    ("slug", "host", "base", "expected"),
    [
        ("shop-b", "b.example.test", "platform.test", "https://shop-b.platform.test/"),
        ("shop-b", "b.example.test", "", "https://b.example.test/"),
        ("shop-b", None, "", ""),
    ],
)
async def test_default_webapp_url_comes_from_the_shops_default_host(
    slug, host, base, expected
) -> None:
    assert await default_webapp_url(FakeHosts(slug, host), base, "s") == expected


async def test_webapp_url_setting_falls_back_to_the_shops_own_host(
    db_session, store_id, store_b
) -> None:
    settings = settings_service_factory(FixedClock(NOW))(db_session)
    assert await settings.get("telegram.webapp_url", store_b) == f"https://{HOST_B}/"
