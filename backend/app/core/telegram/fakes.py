from dataclasses import replace
from datetime import datetime

from app.core.telegram.entities import LinkedUser, StoredCallback, TelegramChat


class InMemoryTelegramChatRepo:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, int], TelegramChat] = {}

    async def get(self, store_id: str, telegram_id: int) -> TelegramChat | None:
        return self.rows.get((store_id, telegram_id))

    async def save(self, chat: TelegramChat) -> None:
        self.rows[(chat.store_id, chat.telegram_id)] = chat


class InMemoryTelegramUsers:
    def __init__(self) -> None:
        self.users: dict[int, list[LinkedUser]] = {}

    def add(self, telegram_id: int, user: LinkedUser) -> None:
        self.users.setdefault(telegram_id, []).append(user)

    def unlink(self, telegram_id: int) -> None:
        self.users.pop(telegram_id, None)

    def linked(self, telegram_id: int) -> list[LinkedUser]:
        return self.users.get(telegram_id, [])

    async def by_telegram_id(self, store_id: str, telegram_id: int) -> LinkedUser | None:
        users = self.users.get(telegram_id)
        return users[0] if users else None

    async def set_locale(self, store_id: str, telegram_id: int, locale: str) -> None:
        self.users[telegram_id] = [replace(u, locale=locale) for u in self.linked(telegram_id)]


class InMemoryCallbackRepo:
    def __init__(self) -> None:
        self.rows: dict[str, StoredCallback] = {}

    async def add(self, callback: StoredCallback) -> None:
        self.rows[callback.id] = callback

    async def get(self, store_id: str, callback_id: str) -> StoredCallback | None:
        stored = self.rows.get(callback_id)
        return stored if stored and stored.store_id == store_id else None

    async def mark_used(self, store_id: str, callback_id: str, used_at: datetime) -> bool:
        stored = self.rows[callback_id]
        if stored.store_id != store_id or stored.used_at is not None:
            return False
        self.rows[callback_id] = replace(stored, used_at=used_at)
        return True

    async def prune_expired(self, store_id: str, now: datetime, limit: int) -> int:
        expired = [
            key
            for key, row in self.rows.items()
            if row.store_id == store_id and row.expires_at < now
        ][:limit]
        for key in expired:
            del self.rows[key]
        return len(expired)
