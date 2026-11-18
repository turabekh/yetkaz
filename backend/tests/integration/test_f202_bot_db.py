from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from aiogram import Bot
from sqlalchemy import select

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.messaging.fakes import FakeMessenger
from app.core.telegram.service import CallbackService, TelegramChatService
from app.infra.db.models import BotCallbackRow, StoreRow, TelegramChatRow, UserRow
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramChatRepo, SqlTelegramUsers
from tests.bot.builders import NOW, callback_update, text_update

ZARA = 2002


async def test_language_choice_persists_and_syncs_linked_user(db_session) -> None:
    store_id = new_id()
    db_session.add(StoreRow(id=store_id, name="Zara do'kon", slug=f"s-{store_id}"))
    await db_session.flush()
    user = UserRow(
        id=new_id(),
        store_id=store_id,
        username=f"zara-{store_id[:6]}",
        password_hash="x",
        roles=["owner"],
        locale="uz",
        telegram_id=ZARA,
    )
    db_session.add(user)
    await db_session.flush()
    clock = FixedClock(NOW)
    messenger = FakeMessenger()

    async def webapp_url() -> str:
        return ""

    @asynccontextmanager
    async def scope() -> AsyncIterator[TelegramChatService]:
        yield TelegramChatService(
            SqlTelegramChatRepo(db_session),
            SqlTelegramUsers(db_session),
            CallbackService(SqlCallbackRepo(db_session), clock, store_id),
            clock,
            store_id,
            webapp_url,
        )

    dispatcher = build_dispatcher(BotServices(scope, messenger))
    bot = Bot("123456:TEST")
    await dispatcher.feed_update(bot, text_update(ZARA, "/language"))
    picker = messenger.sent()[-1]
    data = next(
        row[0].callback
        for row in picker.keyboard.rows
        if row[0].text == CATALOGUES["ru"]["language_name"]
    )
    await dispatcher.feed_update(bot, callback_update(ZARA, data))
    await dispatcher.feed_update(bot, callback_update(ZARA, data))

    chat = await db_session.scalar(
        select(TelegramChatRow).where(TelegramChatRow.telegram_id == ZARA)
    )
    assert (chat.locale, chat.user_id) == ("ru", user.id)
    await db_session.refresh(user)
    assert user.locale == "ru"
    used = await db_session.scalar(
        select(BotCallbackRow).where(BotCallbackRow.id == data.split(":")[1])
    )
    assert used.used_at is not None
    assert messenger.outbox[-1].text == CATALOGUES["ru"]["already_done"]


async def test_sql_issue_prunes_expired_callbacks_and_locale_syncs_every_account(
    db_session,
) -> None:
    store_id = new_id()
    db_session.add(StoreRow(id=store_id, name="Sam do'kon", slug=f"s-{store_id}"))
    await db_session.flush()
    for name in ("sam-a", "sam-b"):
        db_session.add(
            UserRow(
                id=new_id(),
                store_id=store_id,
                username=f"{name}-{store_id[:6]}",
                password_hash="x",
                roles=["courier"],
                locale="ru",
                telegram_id=ZARA + 1,
            )
        )
    db_session.add(
        BotCallbackRow(
            id="expired1",
            store_id=store_id,
            action="lang",
            payload={},
            expires_at=NOW - timedelta(seconds=1),
        )
    )
    await db_session.flush()
    await CallbackService(SqlCallbackRepo(db_session), FixedClock(NOW), store_id).issue(
        "lang", {"locale": "uz"}
    )
    assert await db_session.get(BotCallbackRow, "expired1") is None
    await SqlTelegramUsers(db_session).set_locale(store_id, ZARA + 1, "uz")
    locales = await db_session.scalars(select(UserRow.locale).where(UserRow.store_id == store_id))
    assert list(locales) == ["uz", "uz"]
