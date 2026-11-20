from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app.core.accounts.entities import User
from app.core.accounts.ports import UserRepo
from app.core.accounts.service import new_telegram_customer
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_PROCESS, Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import (
    FileTooLarge,
    Messenger,
)
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage
from app.core.voice.entities import (
    IntakeResult,
    TelegramSender,
    VoiceMessage,
    VoiceRequest,
    VoiceStatus,
)
from app.core.voice.errors import VoiceAccountInactive, VoiceTooLarge, VoiceTooLong, VoiceTooMany
from app.core.voice.ports import VoiceRequestRepo

AUDIO_CONTENT_TYPE = "audio/ogg"
ERROR_TOO_LARGE = "voice.too_large"
ERROR_DOWNLOAD_FAILED = "voice.download_failed"
ERROR_STORE_FAILED = "voice.store_failed"


def process_dedupe_key(request_id: str) -> str:
    return f"{VOICE_PROCESS}:{request_id}"


def audio_key(store_id: str, request_id: str) -> str:
    return f"voice/{store_id}/{request_id}.ogg"


def language_locale(code: str | None) -> str:
    return "ru" if (code or "").lower().startswith("ru") else "uz"


def sender_locale(user: User | None, sender: TelegramSender, chat_locale: str | None = None) -> str:
    if user is not None and user.locale in ("uz", "ru"):
        return user.locale
    if chat_locale in ("uz", "ru"):
        return chat_locale
    return language_locale(sender.language_code)


@dataclass
class VoiceIntakeService:
    repo: VoiceRequestRepo
    users: UserRepo
    settings: SettingsService
    jobs: JobsService
    audit: AuditService
    clock: Clock
    store_id: str

    async def receive(
        self, sender: TelegramSender, message: VoiceMessage, chat_locale: str | None = None
    ) -> IntakeResult:
        existing = await self.repo.by_message(self.store_id, message.chat_id, message.message_id)
        if existing is not None:
            return await self.known(existing, sender, chat_locale)
        max_seconds = await self.settings.get("voice.max_seconds", self.store_id)
        if message.duration_seconds > max_seconds:
            raise VoiceTooLong(fields={"max_seconds": str(max_seconds)})
        max_bytes = await self.settings.get("voice.max_bytes", self.store_id)
        if message.size_bytes is not None and message.size_bytes > max_bytes:
            raise VoiceTooLarge(fields={"max_bytes": str(max_bytes)})
        user = await self.customer_for(sender, chat_locale)
        now = self.clock.now()
        request = VoiceRequest(
            id=new_id(),
            store_id=self.store_id,
            user_id=user.id,
            telegram_chat_id=message.chat_id,
            telegram_message_id=message.message_id,
            telegram_file_id=message.file_id,
            telegram_file_unique_id=message.file_unique_id,
            duration_seconds=message.duration_seconds,
            status=VoiceStatus.RECEIVED,
            created_at=now,
            updated_at=now,
            mime_type=message.mime_type,
            size_bytes=message.size_bytes,
        )
        if not await self.repo.add_once(request):
            raced = await self.repo.by_message(self.store_id, message.chat_id, message.message_id)
            if raced is None:
                raise RuntimeError("voice request vanished")
            return await self.known(raced, sender, chat_locale)
        await self.jobs.enqueue(
            VOICE_PROCESS,
            {"request_id": request.id},
            self.store_id,
            dedupe_key=process_dedupe_key(request.id),
        )
        await self.audit.record(
            "voice.received",
            "voice_request",
            request.id,
            after={
                "duration_seconds": request.duration_seconds,
                "size_bytes": request.size_bytes,
                "status": request.status.value,
            },
            store_id=self.store_id,
            actor_id=user.id,
        )
        return IntakeResult(request, True, sender_locale(user, sender, chat_locale))

    async def known(
        self, request: VoiceRequest, sender: TelegramSender, chat_locale: str | None
    ) -> IntakeResult:
        user = await self.users.get(request.user_id)
        return IntakeResult(request, False, sender_locale(user, sender, chat_locale))

    async def customer_for(self, sender: TelegramSender, chat_locale: str | None) -> User:
        user = await self.users.get_customer_by_telegram_id(self.store_id, sender.telegram_id)
        if user is not None:
            if not user.active:
                raise VoiceAccountInactive()
            await self.check_rate(user.id)
            return user
        user = new_telegram_customer(
            self.store_id,
            sender.telegram_id,
            sender.full_name,
            sender_locale(None, sender, chat_locale),
            self.clock.now(),
        )
        await self.users.add(user)
        await self.audit.record(
            "account.telegram_bot_customer",
            "user",
            user.id,
            after={"telegram_id": sender.telegram_id, "created": True, "via": "voice"},
            store_id=self.store_id,
            actor_id=user.id,
        )
        return user

    async def check_rate(self, user_id: str) -> None:
        limit = await self.settings.get("voice.max_per_hour", self.store_id)
        since = self.clock.now() - timedelta(hours=1)
        if await self.repo.count_since(self.store_id, user_id, since) >= limit:
            raise VoiceTooMany(fields={"max_per_hour": str(limit)})


@dataclass(frozen=True)
class OperatorNotice:
    chat_id: int
    text: str


@dataclass(frozen=True)
class PendingAudio:
    request: VoiceRequest
    max_bytes: int
    max_attempts: int


@dataclass
class VoiceAudioService:
    repo: VoiceRequestRepo
    users: UserRepo
    settings: SettingsService
    storage: FileStorage
    messenger: Messenger
    audit: AuditService
    clock: Clock
    after_stored: Callable[[VoiceRequest], Awaitable[None]] | None = None

    async def pending(self, store_id: str, request_id: str) -> PendingAudio | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.RECEIVED or request.audio_key:
            return None
        return PendingAudio(
            request,
            await self.settings.get("voice.max_bytes", store_id),
            await self.settings.get("system.job_max_attempts", store_id),
        )

    async def download(self, pending: PendingAudio) -> bytes:
        return await self.messenger.download(pending.request.telegram_file_id, pending.max_bytes)

    async def store(self, store_id: str, request_id: str, data: bytes) -> VoiceRequest | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.RECEIVED or request.audio_key:
            return None
        key = audio_key(store_id, request_id)
        await self.storage.put(key, data, AUDIO_CONTENT_TYPE)
        await self.repo.set_audio(store_id, request_id, key, len(data), self.clock.now())
        stored = await self.repo.get(store_id, request_id)
        if stored is not None and self.after_stored is not None:
            await self.after_stored(stored)
        return stored

    async def hand_to_operator(
        self, store_id: str, request_id: str, error: str
    ) -> OperatorNotice | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.RECEIVED:
            return None
        await self.repo.set_status(
            store_id, request_id, VoiceStatus.NEEDS_OPERATOR, error, self.clock.now()
        )
        await self.audit.record(
            "voice.needs_operator",
            "voice_request",
            request_id,
            before={"status": request.status.value},
            after={"status": VoiceStatus.NEEDS_OPERATOR.value, "error": error},
            store_id=store_id,
            actor_id=None,
        )
        user = await self.users.get(request.user_id)
        locale = user.locale if user is not None and user.locale in ("uz", "ru") else "uz"
        text = str(await self.settings.get(f"voice.operator_help_{locale}", store_id) or "")
        return OperatorNotice(request.telegram_chat_id, text) if text else None

    async def notify(self, notice: OperatorNotice) -> None:
        with suppress(Exception):
            await self.messenger.send(notice.chat_id, notice.text)


def voice_process_handler(
    service: Callable[[Any], VoiceAudioService],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        request_id = payload.get("request_id")
        if not isinstance(request_id, str):
            return
        async with factory() as session:
            pending = await service(session).pending(context.store_id, request_id)
        if pending is None:
            return
        last = context.attempt >= pending.max_attempts
        try:
            data = await service(None).download(pending)
        except FileTooLarge:
            failure = ERROR_TOO_LARGE
        except Exception:
            if not last:
                raise
            failure = ERROR_DOWNLOAD_FAILED
        else:
            try:
                async with factory() as session:
                    await service(session).store(context.store_id, request_id, data)
                return
            except Exception:
                if not last:
                    raise
                failure = ERROR_STORE_FAILED
        async with factory() as session:
            notice = await service(session).hand_to_operator(context.store_id, request_id, failure)
        if notice is not None:
            await service(None).notify(notice)

    return handle
