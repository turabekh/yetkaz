from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from aiogram import Bot
from sqlalchemy import select

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.core.accounts.address_drafts import AddressDraftService
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.messaging.fakes import FakeMessenger
from app.core.telegram.service import CallbackService, TelegramChatService
from app.infra.accounts import audit_service_factory
from app.infra.addresses import address_service_factory
from app.infra.db.models import AddressRow, AuditLogRow, StoreRow, TelegramChatRow, UserRow
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.addresses import SqlChatStateRepo
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramChatRepo, SqlTelegramUsers
from tests.bot.builders import NOW, contact_update, location_update, text_update

ALI = 707070


async def test_bot_location_landmark_contact_saves_a_real_address_row(db_session) -> None:
    store_id = new_id()
    db_session.add(StoreRow(id=store_id, name="Ali do'kon", slug=f"s-{store_id}"))
    await db_session.flush()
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
    async def address_scope() -> AsyncIterator[AddressDraftService]:
        yield AddressDraftService(
            SqlChatStateRepo(db_session),
            SqlUserRepo(db_session),
            address_service_factory(clock)(db_session),
            audit_service_factory(clock)(db_session),
            clock,
            store_id,
        )

    dispatcher = build_dispatcher(BotServices(chat_scope, messenger, addresses=address_scope))
    bot = Bot("123456:TEST")
    await dispatcher.feed_update(bot, location_update(ALI, 40.5, 72.5))
    chat = await db_session.scalar(
        select(TelegramChatRow).where(
            TelegramChatRow.store_id == store_id, TelegramChatRow.telegram_id == ALI
        )
    )
    assert chat.state["step"] == "address_landmark"
    await dispatcher.feed_update(bot, text_update(ALI, "Masjid yonida"))
    await dispatcher.feed_update(bot, contact_update(ALI, "+998 90 111 22 33", owner_id=ALI))
    assert messenger.sent()[-1].text == "Manzil saqlandi: Masjid yonida."

    customer = await db_session.scalar(
        select(UserRow).where(UserRow.store_id == store_id, UserRow.telegram_id == ALI)
    )
    assert customer.roles == ["customer"]
    rows = (
        await db_session.scalars(select(AddressRow).where(AddressRow.user_id == customer.id))
    ).all()
    assert [(r.landmark, r.phone, r.is_default, str(r.lat)) for r in rows] == [
        ("Masjid yonida", "+998901112233", True, "40.500000")
    ]
    await db_session.refresh(chat)
    assert chat.state is None
    audits = (
        await db_session.scalars(select(AuditLogRow.action).where(AuditLogRow.store_id == store_id))
    ).all()
    assert "account.telegram_bot_customer" in audits
