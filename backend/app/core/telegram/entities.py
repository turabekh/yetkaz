from dataclasses import dataclass
from datetime import datetime

LOCALES = ("uz", "ru")


@dataclass
class TelegramChat:
    store_id: str
    telegram_id: int
    locale: str | None
    first_seen: datetime
    last_seen: datetime
    user_id: str | None = None


@dataclass(frozen=True)
class LinkedUser:
    id: str
    locale: str
    roles: tuple[str, ...]


@dataclass(frozen=True)
class StoredCallback:
    id: str
    store_id: str
    action: str
    payload: dict
    expires_at: datetime
    used_at: datetime | None = None
