from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.telegram.entities import LinkedUser, StoredCallback, TelegramChat
from app.core.telegram.status import BotStatus
from app.infra.db.models import (
    BotCallbackRow,
    TelegramBotStatusRow,
    TelegramChatRow,
    UserRow,
)


class SqlTelegramChatRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, store_id: str, telegram_id: int) -> TelegramChat | None:
        row = await self.session.scalar(
            select(TelegramChatRow).where(
                TelegramChatRow.store_id == store_id, TelegramChatRow.telegram_id == telegram_id
            )
        )
        if row is None:
            return None
        return TelegramChat(
            row.store_id, row.telegram_id, row.locale, row.first_seen, row.last_seen, row.user_id
        )

    async def save(self, chat: TelegramChat) -> None:
        values = {
            "store_id": chat.store_id,
            "telegram_id": chat.telegram_id,
            "locale": chat.locale,
            "first_seen": chat.first_seen,
            "last_seen": chat.last_seen,
            "user_id": chat.user_id,
        }
        statement = insert(TelegramChatRow).values(**values)
        await self.session.execute(
            statement.on_conflict_do_update(
                index_elements=["store_id", "telegram_id"],
                set_={
                    "locale": statement.excluded.locale,
                    "last_seen": statement.excluded.last_seen,
                    "user_id": statement.excluded.user_id,
                },
            )
        )


class SqlTelegramUsers:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def by_telegram_id(self, store_id: str, telegram_id: int) -> LinkedUser | None:
        row = await self.session.scalar(
            select(UserRow)
            .where(UserRow.store_id == store_id, UserRow.telegram_id == telegram_id)
            .order_by(UserRow.created_at)
            .limit(1)
        )
        if row is None:
            return None
        return LinkedUser(row.id, row.locale, tuple(row.roles))

    async def set_locale(self, store_id: str, telegram_id: int, locale: str) -> None:
        await self.session.execute(
            update(UserRow)
            .where(UserRow.store_id == store_id, UserRow.telegram_id == telegram_id)
            .values(locale=locale)
        )


class SqlCallbackRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, callback: StoredCallback) -> None:
        self.session.add(
            BotCallbackRow(
                id=callback.id,
                store_id=callback.store_id,
                action=callback.action,
                payload=callback.payload,
                expires_at=callback.expires_at,
            )
        )
        await self.session.flush()

    async def get(self, store_id: str, callback_id: str) -> StoredCallback | None:
        row = await self.session.scalar(
            select(BotCallbackRow).where(
                BotCallbackRow.store_id == store_id, BotCallbackRow.id == callback_id
            )
        )
        if row is None:
            return None
        return StoredCallback(
            row.id, row.store_id, row.action, dict(row.payload), row.expires_at, row.used_at
        )

    async def mark_used(self, store_id: str, callback_id: str, used_at: datetime) -> bool:
        result = await self.session.execute(
            update(BotCallbackRow)
            .where(
                BotCallbackRow.store_id == store_id,
                BotCallbackRow.id == callback_id,
                BotCallbackRow.used_at.is_(None),
            )
            .values(used_at=used_at)
        )
        return result.rowcount == 1

    async def prune_expired(self, store_id: str, now: datetime, limit: int) -> int:
        expired = (
            select(BotCallbackRow.id)
            .where(BotCallbackRow.store_id == store_id, BotCallbackRow.expires_at < now)
            .limit(limit)
        )
        result = await self.session.execute(
            delete(BotCallbackRow).where(BotCallbackRow.id.in_(expired))
        )
        return result.rowcount or 0


class SqlBotStatusRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, store_id: str) -> BotStatus | None:
        row = await self.session.get(TelegramBotStatusRow, store_id)
        if row is None:
            return None
        return BotStatus(
            row.store_id,
            row.bot_username,
            row.webhook_url,
            row.state,
            row.last_error,
            row.checked_at,
        )

    async def save(self, status: BotStatus) -> None:
        values = {
            "bot_username": status.bot_username,
            "webhook_url": status.webhook_url,
            "state": status.state,
            "last_error": status.last_error,
            "checked_at": status.checked_at,
        }
        await self.session.execute(
            insert(TelegramBotStatusRow)
            .values(store_id=status.store_id, **values)
            .on_conflict_do_update(index_elements=["store_id"], set_=values)
        )

    async def delete(self, store_id: str) -> None:
        await self.session.execute(
            delete(TelegramBotStatusRow).where(TelegramBotStatusRow.store_id == store_id)
        )
