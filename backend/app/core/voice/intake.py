from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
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
from app.core.voice.audio import AudioConversionFailed
from app.core.voice.entities import (
    IntakeResult,
    TelegramSender,
    VoiceMessage,
    VoiceRequest,
    VoiceStatus,
)
from app.core.voice.errors import VoiceAccountInactive, VoiceTooLarge, VoiceTooLong, VoiceTooMany
from app.core.voice.parsing import (
    LlmOrderParser,
    LlmRejected,
    ParseContext,
    ParseResult,
    RequestedItem,
    RuleOrderParser,
    grounded,
)
from app.core.voice.ports import VoiceHintRepo, VoiceRequestRepo
from app.core.voice.stt import SpeechToText, SttRejected, Transcript

AUDIO_CONTENT_TYPE = "audio/ogg"
ERROR_TOO_LARGE = "voice.too_large"
ERROR_DOWNLOAD_FAILED = "voice.download_failed"
ERROR_STORE_FAILED = "voice.store_failed"
ERROR_STT_UNAVAILABLE = "stt_unavailable"
ERROR_STT_FAILED = "stt_failed"
ERROR_STT_REJECTED = "stt_rejected"
ERROR_AUDIO_CONVERSION = "audio_conversion_failed"
ERROR_AUDIO_MISSING = "voice.audio_missing"
ERROR_MATCHER_PENDING = "matcher_pending"
ERROR_CHAT_MESSAGE = "chat_message"
CUSTOMER_MESSAGES = {
    ERROR_MATCHER_PENDING: "voice.operator_pending",
    ERROR_CHAT_MESSAGE: "voice.operator_chat",
}
CHAT_INTENTS = frozenset({"question", "other"})
HINT_PRODUCTS = 200
HINT_ALIASES = 100
HINT_WINDOW = timedelta(days=90)
SttSelector = Callable[[SettingsService, str], Awaitable[SpeechToText | None]]
LlmSelector = Callable[[SettingsService, str], Awaitable[LlmOrderParser | None]]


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


@dataclass(frozen=True)
class PendingTranscript:
    request: VoiceRequest
    stt: SpeechToText | None
    hints: list[str]
    locale: str
    max_attempts: int


@dataclass(frozen=True)
class PendingParse:
    request: VoiceRequest
    text: str
    context: ParseContext
    rule: ParseResult
    llm: LlmOrderParser | None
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
    hints: VoiceHintRepo | None = None
    select_stt: SttSelector | None = None
    select_llm: LlmSelector | None = None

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
        if request is None or request.status not in (VoiceStatus.RECEIVED, VoiceStatus.TRANSCRIBED):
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
        key = CUSTOMER_MESSAGES.get(error, "voice.operator_help")
        text = str(await self.settings.get(f"{key}_{locale}", store_id) or "")
        return OperatorNotice(request.telegram_chat_id, text) if text else None

    async def notify(self, notice: OperatorNotice) -> None:
        with suppress(Exception):
            await self.messenger.send(notice.chat_id, notice.text)

    async def transcription(self, store_id: str, request_id: str) -> PendingTranscript | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.RECEIVED or not request.audio_key:
            return None
        max_attempts = await self.settings.get("system.job_max_attempts", store_id)
        stt = await self.select_stt(self.settings, store_id) if self.select_stt else None
        if stt is None:
            return PendingTranscript(request, None, [], "uz", max_attempts)
        user = await self.users.get(request.user_id)
        locale = user.locale if user is not None and user.locale in ("uz", "ru") else "uz"
        return PendingTranscript(
            request, stt, await self.hint_list(store_id, request.user_id), locale, max_attempts
        )

    async def hint_list(self, store_id: str, user_id: str) -> list[str]:
        if self.hints is None:
            return []
        since = self.clock.now() - HINT_WINDOW
        names = await self.hints.popular_product_names(store_id, since, HINT_PRODUCTS)
        aliases = await self.hints.customer_aliases(store_id, user_id, HINT_ALIASES)
        return names + aliases

    async def read_audio(self, key: str) -> bytes:
        stored = await self.storage.get(key)
        if stored is None:
            raise StoredAudioMissing()
        return stored[0]

    async def save_transcript(
        self, store_id: str, request_id: str, transcript: Transcript
    ) -> OperatorNotice | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.RECEIVED:
            return None
        await self.repo.set_transcript(
            store_id,
            request_id,
            transcript.text,
            transcript.language,
            confidence_value(transcript.confidence),
            transcript.provider,
            self.clock.now(),
        )
        await self.audit.record(
            "voice.transcribed",
            "voice_request",
            request_id,
            before={"status": request.status.value},
            after={
                "status": VoiceStatus.TRANSCRIBED.value,
                "provider": transcript.provider,
                "language": transcript.language,
                "chars": len(transcript.text),
            },
            store_id=store_id,
            actor_id=None,
        )
        return None

    async def parsing(self, store_id: str, request_id: str) -> PendingParse | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.TRANSCRIBED or request.parsed:
            return None
        language = request.transcript_language
        if language not in ("uz", "ru"):
            user = await self.users.get(request.user_id)
            language = user.locale if user is not None and user.locale in ("uz", "ru") else None
        context = ParseContext(open_proposal=False, language=language)
        rule = RuleOrderParser().parse_text(request.transcript or "", context)
        llm = await self.select_llm(self.settings, store_id) if self.select_llm else None
        if llm is not None:
            always = bool(await self.settings.get("voice.llm_always", store_id))
            if not (always or not rule.items or rule.intent == "other" or not rule.confident):
                llm = None
        return PendingParse(
            request,
            request.transcript or "",
            context,
            rule,
            llm,
            await self.settings.get("system.job_max_attempts", store_id),
        )

    async def save_parse(
        self,
        store_id: str,
        request_id: str,
        result: ParseResult,
        provider: str | None = None,
        model: str | None = None,
    ) -> OperatorNotice | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.TRANSCRIBED or request.parsed:
            return None
        parsed = parsed_json(result, provider, model)
        await self.repo.set_parsed(store_id, request_id, parsed, self.clock.now())
        await self.audit.record(
            "voice.parsed",
            "voice_request",
            request_id,
            after={
                "intent": result.intent,
                "items": len(result.items),
                "parser": result.parser,
                "provider": provider,
                "model": model,
                "confident": result.confident,
                "language": result.language,
            },
            store_id=store_id,
            actor_id=None,
        )
        # AI-CONTEXT: F-304 matcher continues here for order/add/remove instead of the operator.
        reason = (
            ERROR_CHAT_MESSAGE
            if result.intent in CHAT_INTENTS or not result.items
            else ERROR_MATCHER_PENDING
        )
        return await self.hand_to_operator(store_id, request_id, reason)


def item_json(item: RequestedItem) -> dict[str, Any]:
    return {
        "phrase": item.phrase,
        "qty": None if item.qty is None else str(item.qty),
        "unit": item.unit,
        "note": item.note,
    }


def parsed_json(
    result: ParseResult, provider: str | None = None, model: str | None = None
) -> dict[str, Any]:
    return {
        "intent": result.intent,
        "items": [item_json(item) for item in result.items],
        "removed": [item_json(item) for item in result.removed],
        "confident": result.confident,
        "parser": result.parser,
        "provider": provider,
        "model": model,
        "language": result.language,
    }


async def parse_stage(
    service: Callable[[Any], VoiceAudioService],
    factory: Callable[[], AbstractAsyncContextManager[Any]],
    context: JobContext,
    request_id: str,
) -> None:
    async with factory() as session:
        job = await service(session).parsing(context.store_id, request_id)
    if job is None:
        return
    result, provider, model = job.rule, None, None
    if job.llm is not None:
        try:
            answer = await job.llm.parse(job.text, job.context)
        except LlmRejected:
            answer = None
        except Exception:
            if context.attempt < job.max_attempts:
                raise
            answer = None
        if answer is not None:
            checked = grounded(answer, job.text, job.context)
            if checked.items or not answer.items or not job.rule.items:
                result, provider, model = checked, job.llm.name, job.llm.model
    async with factory() as session:
        notice = await service(session).save_parse(
            context.store_id, request_id, result, provider, model
        )
    if notice is not None:
        await service(None).notify(notice)


class StoredAudioMissing(Exception):
    pass


def confidence_value(value: float | None) -> Decimal | None:
    if value is None or value != value:
        return None
    return Decimal(str(min(max(value, 0.0), 1.0))).quantize(Decimal("0.001"))


async def transcribe_stage(
    service: Callable[[Any], VoiceAudioService],
    factory: Callable[[], AbstractAsyncContextManager[Any]],
    context: JobContext,
    request_id: str,
) -> None:
    async with factory() as session:
        job = await service(session).transcription(context.store_id, request_id)
    if job is None:
        await parse_stage(service, factory, context, request_id)
        return
    failure = ERROR_STT_UNAVAILABLE
    if job.stt is not None:
        last = context.attempt >= job.max_attempts
        try:
            audio = await service(None).read_audio(job.request.audio_key or "")
            transcript = await job.stt.transcribe(audio, AUDIO_CONTENT_TYPE, job.hints, job.locale)
        except StoredAudioMissing:
            failure = ERROR_AUDIO_MISSING
        except SttRejected:
            failure = ERROR_STT_REJECTED
        except AudioConversionFailed:
            failure = ERROR_AUDIO_CONVERSION
        except Exception:
            if not last:
                raise
            failure = ERROR_STT_FAILED
        else:
            async with factory() as session:
                notice = await service(session).save_transcript(
                    context.store_id, request_id, transcript
                )
            if notice is not None:
                await service(None).notify(notice)
            await parse_stage(service, factory, context, request_id)
            return
    async with factory() as session:
        notice = await service(session).hand_to_operator(context.store_id, request_id, failure)
    if notice is not None:
        await service(None).notify(notice)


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
            await transcribe_stage(service, factory, context, request_id)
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
            except Exception:
                if not last:
                    raise
                failure = ERROR_STORE_FAILED
            else:
                await transcribe_stage(service, factory, context, request_id)
                return
        async with factory() as session:
            notice = await service(session).hand_to_operator(context.store_id, request_id, failure)
        if notice is not None:
            await service(None).notify(notice)

    return handle
