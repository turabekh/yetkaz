import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from enum import StrEnum

from app.core.clock import Clock
from app.core.telegram.entities import LOCALES, StoredCallback, TelegramChat
from app.core.telegram.ports import CallbackRepo, TelegramChatRepo, TelegramUserLookup

CALLBACK_TTL = timedelta(hours=24)
SET_LANGUAGE = "lang"


class CallbackOutcome(StrEnum):
    DONE = "done"
    ALREADY_DONE = "already_done"
    EXPIRED = "expired"


@dataclass(frozen=True)
class ChatView:
    locale: str | None
    webapp_url: str


@dataclass(frozen=True)
class LanguageResult:
    outcome: CallbackOutcome
    view: ChatView


PRUNE_BATCH = 100


class CallbackService:
    def __init__(self, repo: CallbackRepo, clock: Clock, store_id: str) -> None:
        self.repo = repo
        self.clock = clock
        self.store_id = store_id

    async def issue(self, action: str, payload: dict, ttl: timedelta = CALLBACK_TTL) -> str:
        callback_id = secrets.token_urlsafe(9)
        now = self.clock.now()
        await self.repo.prune_expired(self.store_id, now, PRUNE_BATCH)
        expires_at = now + ttl
        await self.repo.add(StoredCallback(callback_id, self.store_id, action, payload, expires_at))
        return f"{action}:{callback_id}"

    async def peek(self, data: str) -> StoredCallback | None:
        action, _, callback_id = data.partition(":")
        stored = await self.repo.get(self.store_id, callback_id)
        if stored is None or stored.action != action:
            return None
        return stored

    async def consume(self, data: str) -> tuple[CallbackOutcome, StoredCallback | None]:
        action, _, callback_id = data.partition(":")
        stored = await self.repo.get(self.store_id, callback_id)
        if stored is None or stored.action != action:
            return CallbackOutcome.EXPIRED, None
        if stored.used_at is not None:
            return CallbackOutcome.ALREADY_DONE, stored
        now = self.clock.now()
        if stored.expires_at <= now:
            return CallbackOutcome.EXPIRED, stored
        if not await self.repo.mark_used(self.store_id, callback_id, now):
            return CallbackOutcome.ALREADY_DONE, stored
        return CallbackOutcome.DONE, stored


class TelegramChatService:
    def __init__(
        self,
        chats: TelegramChatRepo,
        users: TelegramUserLookup,
        callbacks: CallbackService,
        clock: Clock,
        store_id: str,
        webapp_url: Callable[[], Awaitable[str]],
    ) -> None:
        self.chats = chats
        self.users = users
        self.callbacks = callbacks
        self.clock = clock
        self.store_id = store_id
        self.webapp_url = webapp_url

    async def touch(self, telegram_id: int) -> TelegramChat:
        now = self.clock.now()
        chat = await self.chats.get(self.store_id, telegram_id)
        if chat is None:
            chat = TelegramChat(self.store_id, telegram_id, None, now, now)
        else:
            chat = replace(chat, last_seen=now)
        user = await self.users.by_telegram_id(self.store_id, telegram_id)
        if user is None:
            chat = replace(chat, user_id=None)
        else:
            chat = replace(chat, user_id=user.id, locale=user.locale)
        await self.chats.save(chat)
        return chat

    async def view(self, chat: TelegramChat) -> ChatView:
        return ChatView(chat.locale, (await self.webapp_url()).strip())

    async def start(self, telegram_id: int) -> ChatView:
        return await self.view(await self.touch(telegram_id))

    async def current(self, telegram_id: int) -> ChatView:
        return await self.start(telegram_id)

    async def language_choices(self) -> list[tuple[str, str]]:
        return [
            (locale, await self.callbacks.issue(SET_LANGUAGE, {"locale": locale}))
            for locale in LOCALES
        ]

    async def choose_language(self, telegram_id: int, data: str) -> LanguageResult:
        outcome, stored = await self.callbacks.consume(data)
        chat = await self.touch(telegram_id)
        if outcome is CallbackOutcome.DONE and stored is not None:
            locale = stored.payload.get("locale")
            if locale in LOCALES:
                chat = replace(chat, locale=locale)
                await self.chats.save(chat)
                if chat.user_id is not None:
                    await self.users.set_locale(self.store_id, telegram_id, locale)
        return LanguageResult(outcome, await self.view(chat))
