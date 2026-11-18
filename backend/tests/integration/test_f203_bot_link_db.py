from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from aiogram import Bot
from sqlalchemy import select

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.messaging.fakes import FakeMessenger
from app.core.telegram.service import CallbackService, TelegramChatService
from app.infra.accounts import telegram_link_service_factory
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.bot import link_scope
from app.infra.db.models import StoreRow, TelegramChatRow, TelegramLinkCodeRow, UserRow
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramChatRepo, SqlTelegramUsers
from tests.bot.builders import NOW, text_update

ALI = 4004


async def seed(db_session) -> tuple[str, UserRow, UserRow]:
    store_id = new_id()
    db_session.add(StoreRow(id=store_id, name="Ali do'kon", slug=f"s-{store_id}"))
    await db_session.flush()
    rows = [
        UserRow(
            id=new_id(),
            store_id=store_id,
            username=f"{name}-{store_id[:6]}",
            password_hash="x",
            roles=roles,
            locale="ru",
            telegram_id=telegram_id,
        )
        for name, roles, telegram_id in (("ali", ["courier"], None), ("sam", ["picker"], ALI))
    ]
    db_session.add_all(rows)
    await db_session.flush()
    return store_id, rows[0], rows[1]


def harness(db_session, store_id: str) -> tuple[object, FakeMessenger, FixedClock]:
    clock = FixedClock(NOW)
    messenger = FakeMessenger()

    async def webapp_url() -> str:
        return ""

    @asynccontextmanager
    async def chat_scope() -> AsyncIterator[TelegramChatService]:
        yield TelegramChatService(
            SqlTelegramChatRepo(db_session),
            SqlTelegramUsers(db_session),
            CallbackService(SqlCallbackRepo(db_session), clock, store_id),
            clock,
            store_id,
            webapp_url,
        )

    @asynccontextmanager
    async def session_scope() -> AsyncIterator[object]:
        yield db_session

    services = BotServices(
        chat_scope, messenger, link_scope(session_scope, clock, InMemoryLoginThrottle())
    )
    return build_dispatcher(services), messenger, clock


async def test_start_deep_link_from_new_chat_links_real_staff_row(db_session) -> None:
    store_id, ali, sam = await seed(db_session)
    clock = FixedClock(NOW)
    issued = await telegram_link_service_factory(clock, InMemoryLoginThrottle())(
        db_session
    ).issue_code(ali.id)
    dispatcher, messenger, _ = harness(db_session, store_id)
    bot = Bot("123456:TEST")

    await dispatcher.feed_update(bot, text_update(ALI, f"/start link_{issued.code}"))

    await db_session.refresh(ali)
    await db_session.refresh(sam)
    assert (ali.telegram_id, sam.telegram_id) == (ALI, None)
    chat = await db_session.scalar(
        select(TelegramChatRow).where(
            TelegramChatRow.store_id == store_id, TelegramChatRow.telegram_id == ALI
        )
    )
    assert (chat.user_id, chat.locale) == (ali.id, "ru")
    code_row = await db_session.scalar(
        select(TelegramLinkCodeRow).where(TelegramLinkCodeRow.user_id == ali.id)
    )
    assert code_row.used_at is not None
    texts = [m.text for m in messenger.sent()]
    assert texts == [CATALOGUES["ru"]["link_done"].format(username=ali.username)]
    assert issued.code not in texts[0]

    await dispatcher.feed_update(bot, text_update(ALI, f"/link {issued.code}"))
    assert messenger.sent()[-1].text == CATALOGUES["ru"]["link_invalid"]
