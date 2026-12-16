import hashlib
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from app.core.accounts.entities import (
    IssuedLinkCode,
    TelegramLinkCode,
    ThrottleLimits,
    User,
    is_staff,
)
from app.core.accounts.errors import (
    ForbiddenRole,
    SessionExpired,
    TelegramLinkExpired,
    TelegramLinkInvalid,
    TooManyAttempts,
)
from app.core.accounts.ports import LoginThrottle, TelegramLinkCodeRepo, UserRepo
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.settings.service import SettingsService
from app.core.telegram.entities import TelegramChat
from app.core.telegram.ports import TelegramChatRepo

LINK_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LINK_CODE_LENGTH = 8
LINK_CODE_TTL = timedelta(minutes=10)
LINK_THROTTLE = ThrottleLimits(max_per_username=5, max_per_ip=5, window=timedelta(minutes=15))
LINK_THROTTLE_PREFIX = "tg-link:"
LINK_START_PREFIX = "link_"


def hash_link_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def new_link_code() -> str:
    return "".join(secrets.choice(LINK_CODE_ALPHABET) for _ in range(LINK_CODE_LENGTH))


def normalise_link_code(raw: str) -> str | None:
    code = raw.strip().removeprefix(LINK_START_PREFIX).upper()
    if len(code) != LINK_CODE_LENGTH or any(ch not in LINK_CODE_ALPHABET for ch in code):
        return None
    return code


def deep_link(bot_username: str, code: str) -> str | None:
    name = bot_username.strip().removeprefix("@")
    if not name:
        return None
    return f"https://t.me/{name}?start={LINK_START_PREFIX}{code}"


@dataclass
class TelegramLinkService:
    users: UserRepo
    codes: TelegramLinkCodeRepo
    chats: TelegramChatRepo
    throttle: LoginThrottle
    audit: AuditService
    clock: Clock
    settings: SettingsService | None = None
    store_id: str | None = None

    async def bot_username(self, store_id: str) -> str:
        if self.settings is None:
            return ""
        return str(await self.settings.get("telegram.bot_username", store_id) or "")

    async def staff_user(self, user_id: str) -> User:
        user = await self.users.get(user_id)
        if user is None or not user.active:
            raise SessionExpired()
        if not is_staff(user):
            raise ForbiddenRole()
        return user

    async def issue_code(self, user_id: str) -> IssuedLinkCode:
        user = await self.staff_user(user_id)
        now = self.clock.now()
        await self.codes.discard_unused(user.store_id, user.id)
        code = new_link_code()
        expires_at = now + LINK_CODE_TTL
        await self.codes.add(
            TelegramLinkCode(
                new_id(), user.store_id, user.id, hash_link_code(code), expires_at, now
            )
        )
        await self.audit.record(
            "staff.telegram_link_code",
            "user",
            user.id,
            after={"expires_at": expires_at.isoformat()},
            store_id=user.store_id,
        )
        return IssuedLinkCode(
            code, expires_at, deep_link(await self.bot_username(user.store_id), code)
        )

    async def unlink(self, user_id: str) -> User:
        user = await self.staff_user(user_id)
        if user.telegram_id is None:
            return user
        await self.users.set_telegram_id(user, None)
        chat = await self.chats.get(user.store_id, user.telegram_id)
        if chat is not None and chat.user_id == user.id:
            await self.chats.save(replace(chat, user_id=None))
        await self.audit.record(
            "staff.telegram_unlinked",
            "user",
            user.id,
            before={"telegram_id": user.telegram_id},
            store_id=user.store_id,
        )
        return replace(user, telegram_id=None)

    async def link_by_code(self, telegram_id: int, code: str, now: datetime | None = None) -> User:
        now = now or self.clock.now()
        key = f"{LINK_THROTTLE_PREFIX}{telegram_id}"
        if await self.throttle.blocked(key, None, now, LINK_THROTTLE):
            raise TooManyAttempts()
        canonical = normalise_link_code(code)
        stored = await self.codes.get_by_hash(hash_link_code(canonical)) if canonical else None
        foreign = stored is not None and self.store_id not in (None, stored.store_id)
        if stored is None or stored.used_at is not None or foreign:
            await self.throttle.record_failure(key, None, now)
            raise TelegramLinkInvalid()
        if stored.expires_at <= now:
            await self.throttle.record_failure(key, None, now)
            raise TelegramLinkExpired()
        user = await self.users.get(stored.user_id)
        if user is None or not user.active or not is_staff(user):
            await self.throttle.record_failure(key, None, now)
            raise TelegramLinkInvalid()
        if not await self.codes.mark_used(stored.id, now):
            await self.throttle.record_failure(key, None, now)
            raise TelegramLinkInvalid()
        await self.throttle.reset(key)
        moved_from = [
            uid
            for uid in await self.users.clear_staff_telegram_id(user.store_id, telegram_id)
            if uid != user.id
        ]
        await self.users.set_telegram_id(user, telegram_id)
        await self.sync_chat(user, telegram_id, now)
        await self.audit.record(
            "staff.telegram_linked",
            "user",
            user.id,
            before={"telegram_id": user.telegram_id},
            after={"telegram_id": telegram_id, "moved_from": moved_from},
            store_id=user.store_id,
            actor_id=user.id,
        )
        return replace(user, telegram_id=telegram_id)

    async def sync_chat(self, user: User, telegram_id: int, now: datetime) -> None:
        chat = await self.chats.get(user.store_id, telegram_id)
        if chat is None:
            chat = TelegramChat(user.store_id, telegram_id, user.locale, now, now, user.id)
        else:
            chat = replace(chat, user_id=user.id, locale=user.locale, last_seen=now)
        await self.chats.save(chat)
