import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal
from typing import Any, Protocol

from app.core.accounts.entities import User
from app.core.accounts.ports import UserRepo
from app.core.accounts.service import new_telegram_customer
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.flags.service import FlagsService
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
from app.core.voice.acknowledgements import is_acknowledgement
from app.core.voice.audio import AudioConversionFailed
from app.core.voice.entities import (
    IntakeResult,
    TelegramSender,
    TextMessage,
    VoiceMessage,
    VoiceRequest,
    VoiceStatus,
)
from app.core.voice.errors import (
    TextOrderAcknowledgement,
    TextOrdersOff,
    TextOrderTooLong,
    TextOrderTooShort,
    VoiceAccountInactive,
    VoiceOrdersOff,
    VoiceTooLarge,
    VoiceTooLong,
    VoiceTooMany,
)
from app.core.voice.matching import (
    CatalogMatcher,
    LineMatch,
    LlmPick,
    LlmProductPicker,
    MatchResult,
    apply_pick,
)
from app.core.voice.operator import enqueue_operator_alert
from app.core.voice.parsing import (
    LlmOrderParser,
    LlmRejected,
    LlmUnavailable,
    ParseContext,
    ParseResult,
    RequestedItem,
    RuleOrderParser,
    grounded,
)
from app.core.voice.ports import VoiceHintRepo, VoiceRequestRepo
from app.core.voice.proposals import MERGE_KEY, ProposalService, within_merge_window
from app.core.voice.stt import SpeechToText, SttNoSpeech, SttRejected, Transcript

AUDIO_CONTENT_TYPE = "audio/ogg"
TEXT_ORDERS_KEY = "voice.text_orders_enabled"
TEXT_MIN_KEY = "voice.text_min_chars"
TEXT_MAX_KEY = "voice.text_max_chars"
TEXT_PROVIDER = "text"
KIND_TEXT = "text"
ERROR_TOO_LARGE = "voice.too_large"
ERROR_DOWNLOAD_FAILED = "voice.download_failed"
ERROR_STORE_FAILED = "voice.store_failed"
ERROR_STT_UNAVAILABLE = "stt_unavailable"
ERROR_STT_FAILED = "stt_failed"
ERROR_STT_REJECTED = "stt_rejected"
NOT_HEARD_KEY = "voice.not_heard"
ERROR_AUDIO_CONVERSION = "audio_conversion_failed"
ERROR_AUDIO_MISSING = "voice.audio_missing"
ERROR_MATCHER_PENDING = "matcher_pending"
ERROR_CHAT_MESSAGE = "chat_message"
ERROR_PROPOSAL_PENDING = "proposal_pending"
ERROR_LOW_CONFIDENCE = "low_confidence"
ERROR_UNKNOWN_ITEMS = "unknown_items"
ERROR_REMOVE_PENDING = "remove_pending"
ERROR_MATCH_FAILED = "match_failed"
CUSTOMER_MESSAGES = {
    ERROR_MATCHER_PENDING: "voice.operator_pending",
    ERROR_PROPOSAL_PENDING: "voice.operator_pending",
    ERROR_LOW_CONFIDENCE: "voice.operator_pending",
    ERROR_UNKNOWN_ITEMS: "voice.operator_pending",
    ERROR_REMOVE_PENDING: "voice.operator_pending",
    ERROR_MATCH_FAILED: "voice.operator_pending",
    ERROR_CHAT_MESSAGE: "voice.operator_chat",
}
LOG = logging.getLogger(__name__)
CHAT_INTENTS = frozenset({"question", "other"})
HINT_PRODUCTS = 200
HINT_ALIASES = 100
HINT_WINDOW = timedelta(days=90)
SttSelector = Callable[[SettingsService, str], Awaitable[SpeechToText | None]]
LlmSelector = Callable[[SettingsService, str], Awaitable[LlmOrderParser | None]]
PickerSelector = Callable[[SettingsService, str], Awaitable[LlmProductPicker | None]]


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


class OpenProposals(Protocol):
    async def open_for(self, store_id: str, customer_id: str) -> Any: ...


@dataclass
class VoiceIntakeService:
    repo: VoiceRequestRepo
    users: UserRepo
    settings: SettingsService
    jobs: JobsService
    audit: AuditService
    clock: Clock
    store_id: str
    flags: FlagsService
    open_proposals: OpenProposals | None = None

    async def receive(
        self, sender: TelegramSender, message: VoiceMessage, chat_locale: str | None = None
    ) -> IntakeResult:
        if not await self.flags.is_on("voice.orders", self.store_id):
            raise VoiceOrdersOff()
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
        follow_up = await self.adds_to_proposal(user.id)
        return IntakeResult(request, True, sender_locale(user, sender, chat_locale), follow_up)

    async def receive_text(
        self, sender: TelegramSender, message: TextMessage, chat_locale: str | None = None
    ) -> IntakeResult:
        if not bool(await self.settings.get(TEXT_ORDERS_KEY, self.store_id)):
            raise TextOrdersOff()
        existing = await self.repo.by_message(self.store_id, message.chat_id, message.message_id)
        if existing is not None:
            return await self.known(existing, sender, chat_locale)
        text = message.text.strip()
        if is_acknowledgement(text):
            await self.refuse_acknowledgement(sender, chat_locale)
        min_chars = int(await self.settings.get(TEXT_MIN_KEY, self.store_id))
        max_chars = int(await self.settings.get(TEXT_MAX_KEY, self.store_id))
        if len(text) < min_chars:
            raise TextOrderTooShort(fields={"min_chars": str(min_chars)})
        if len(text) > max_chars:
            raise TextOrderTooLong(fields={"max_chars": str(max_chars)})
        user = await self.customer_for(sender, chat_locale, via=KIND_TEXT)
        locale = sender_locale(user, sender, chat_locale)
        now = self.clock.now()
        request = VoiceRequest(
            id=new_id(),
            store_id=self.store_id,
            user_id=user.id,
            telegram_chat_id=message.chat_id,
            telegram_message_id=message.message_id,
            telegram_file_id=None,
            telegram_file_unique_id=None,
            duration_seconds=None,
            status=VoiceStatus.TRANSCRIBED,
            created_at=now,
            updated_at=now,
            provider=TEXT_PROVIDER,
            transcript=text,
            transcript_language=locale,
            kind=KIND_TEXT,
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
            "voice.text_received",
            "voice_request",
            request.id,
            after={"kind": KIND_TEXT, "chars": len(text), "status": request.status.value},
            store_id=self.store_id,
            actor_id=user.id,
        )
        follow_up = await self.adds_to_proposal(user.id)
        return IntakeResult(request, True, locale, follow_up)

    async def refuse_acknowledgement(self, sender: TelegramSender, chat_locale: str | None) -> None:
        user = await self.users.get_customer_by_telegram_id(self.store_id, sender.telegram_id)
        open_proposal = user is not None and await self.has_open_proposal(user.id)
        raise TextOrderAcknowledgement(sender_locale(user, sender, chat_locale), open_proposal)

    async def has_open_proposal(self, customer_id: str) -> bool:
        if self.open_proposals is None:
            return False
        return await self.open_proposals.open_for(self.store_id, customer_id) is not None

    async def adds_to_proposal(self, customer_id: str) -> bool:
        if self.open_proposals is None:
            return False
        proposal = await self.open_proposals.open_for(self.store_id, customer_id)
        now = self.clock.now()
        if proposal is None or proposal.expires_at <= now:
            return False
        minutes = int(await self.settings.get(MERGE_KEY, self.store_id))
        return within_merge_window(proposal, now, minutes)

    async def known(
        self, request: VoiceRequest, sender: TelegramSender, chat_locale: str | None
    ) -> IntakeResult:
        user = await self.users.get(request.user_id)
        follow_up = await self.adds_to_proposal(request.user_id)
        return IntakeResult(request, False, sender_locale(user, sender, chat_locale), follow_up)

    async def customer_for(
        self, sender: TelegramSender, chat_locale: str | None, via: str = "voice"
    ) -> User:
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
            after={"telegram_id": sender.telegram_id, "created": True, "via": via},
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
    purged: bool = False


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


@dataclass(frozen=True)
class PendingMatch:
    request: VoiceRequest
    parse: ParseResult
    result: MatchResult
    picker: LlmProductPicker | None
    pick_min: Decimal = Decimal("0.50")
    sure_base: Decimal = Decimal("0.6")
    max_picks: int = 5
    sure_min: Decimal = Decimal("0.85")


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
    matcher: CatalogMatcher | None = None
    select_picker: PickerSelector | None = None
    proposals: ProposalService | None = None
    jobs: JobsService | None = None

    async def pending(self, store_id: str, request_id: str) -> PendingAudio | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.RECEIVED or request.audio_key:
            return None
        if request.audio_deleted_at is not None:
            return PendingAudio(request, 0, 0, purged=True)
        return PendingAudio(
            request,
            await self.settings.get("voice.max_bytes", store_id),
            await self.settings.get("system.job_max_attempts", store_id),
        )

    async def download(self, pending: PendingAudio) -> bytes:
        return await self.messenger.download(pending.request.telegram_file_id, pending.max_bytes)

    async def store(self, store_id: str, request_id: str, data: bytes) -> VoiceRequest | None:
        request = await self.repo.get(store_id, request_id)
        if (
            request is None
            or request.status != VoiceStatus.RECEIVED
            or request.audio_key
            or request.audio_deleted_at is not None
        ):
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
        if self.jobs is not None:
            await enqueue_operator_alert(self.jobs, store_id, request_id)
        user = await self.users.get(request.user_id)
        locale = user.locale if user is not None and user.locale in ("uz", "ru") else "uz"
        key = CUSTOMER_MESSAGES.get(error, "voice.operator_help")
        text = str(await self.settings.get(f"{key}_{locale}", store_id) or "")
        if request.telegram_chat_id is None:
            return None
        return OperatorNotice(request.telegram_chat_id, text) if text else None

    async def discard_unheard(self, store_id: str, request_id: str) -> OperatorNotice | None:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.RECEIVED:
            return None
        await self.repo.set_status(
            store_id, request_id, VoiceStatus.DISCARDED, ERROR_STT_REJECTED, self.clock.now()
        )
        await self.audit.record(
            "voice.not_heard",
            "voice_request",
            request_id,
            before={"status": request.status.value},
            after={"status": VoiceStatus.DISCARDED.value, "error": ERROR_STT_REJECTED},
            store_id=store_id,
            actor_id=None,
        )
        if request.telegram_chat_id is None:
            return None
        user = await self.users.get(request.user_id)
        locale = user.locale if user is not None and user.locale in ("uz", "ru") else "uz"
        text = str(await self.settings.get(f"{NOT_HEARD_KEY}_{locale}", store_id) or "")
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
        if request is None or request.status != VoiceStatus.TRANSCRIBED or parsed_ready(request):
            return None
        language = request.transcript_language
        if language not in ("uz", "ru"):
            user = await self.users.get(request.user_id)
            language = user.locale if user is not None and user.locale in ("uz", "ru") else None
        open_proposal = (
            self.proposals is not None
            and await self.proposals.mergeable_for(store_id, request.user_id, request.channel)
            is not None
        )
        context = ParseContext(open_proposal=open_proposal, language=language)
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
        if request is None or request.status != VoiceStatus.TRANSCRIBED or parsed_ready(request):
            return None
        parsed = {
            "transcript_confidence": transcript_confidence(request),
            **parsed_json(result, provider, model),
        }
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
        if result.intent in CHAT_INTENTS or not result.items:
            return await self.hand_to_operator(store_id, request_id, ERROR_CHAT_MESSAGE)
        if self.matcher is None:
            return await self.hand_to_operator(store_id, request_id, ERROR_MATCHER_PENDING)
        return None

    async def matching(self, store_id: str, request_id: str) -> PendingMatch | None:
        request = await self.repo.get(store_id, request_id)
        if self.matcher is None or request is None or request.status != VoiceStatus.TRANSCRIBED:
            return None
        if not parsed_ready(request) or "route" in (request.parsed or {}):
            return None
        parse = parse_from_json(request.parsed)
        result = await self.matcher.match(
            store_id, request.user_id, parse, transcript_confidence_value(request)
        )
        if not (
            self.select_picker
            and any(line.status == "unknown" and line.pool for line in result.lines)
        ):
            return PendingMatch(request, parse, result, None)
        return PendingMatch(
            request,
            parse,
            result,
            await self.select_picker(self.settings, store_id),
            Decimal(str(await self.settings.get("voice.llm_pick_min", store_id))),
            Decimal(str(await self.settings.get("voice.llm_sure_base", store_id))),
            int(await self.settings.get("voice.llm_max_picks", store_id)),
            Decimal(str(await self.settings.get("voice.llm_sure_min", store_id))),
        )

    async def proposes(
        self, store_id: str, request: VoiceRequest, result: MatchResult, intent: str
    ) -> bool:
        if self.proposals is None:
            return False
        if result.route == "propose" and intent != "remove":
            return True
        matched = any(line.status != "unknown" for line in result.lines)
        if (
            matched
            and intent != "remove"
            and result.route != "chat"
            and bool(await self.settings.get("voice.propose_partial", store_id))
        ):
            return True
        if await self.proposals.mergeable_for(store_id, request.user_id, request.channel) is None:
            return False
        return any(line.status != "unknown" for line in result.lines)

    async def max_attempts(self, store_id: str) -> int:
        return int(await self.settings.get("system.job_max_attempts", store_id))

    async def save_match(
        self, store_id: str, request_id: str, pending: PendingMatch, lines: list[LineMatch]
    ) -> OperatorNotice | None:
        request = await self.repo.get(store_id, request_id)
        if self.matcher is None or request is None or request.status != VoiceStatus.TRANSCRIBED:
            return None
        if not parsed_ready(request) or "route" in (request.parsed or {}):
            return None
        transcript = transcript_confidence_value(request)
        result = await self.matcher.finish(store_id, pending.parse, lines, transcript)
        parsed = {
            **request.parsed,
            "transcript_confidence": transcript_confidence(request),
            "lines": [line_json(line) for line in result.lines],
            "confidence": str(result.confidence),
            "route": result.route,
        }
        await self.repo.set_match(store_id, request_id, parsed, result.confidence, self.clock.now())
        statuses = [line.status for line in result.lines]
        await self.audit.record(
            "voice.matched",
            "voice_request",
            request_id,
            after={
                "route": result.route,
                "confidence": str(result.confidence),
                "sure": statuses.count("sure"),
                "choice": statuses.count("choice"),
                "unknown": statuses.count("unknown"),
                "llm": sum(
                    1 for line in result.lines if any("llm" in c.sources for c in line.candidates)
                ),
            },
            store_id=store_id,
            actor_id=None,
        )
        if self.proposals is not None and await self.proposes(
            store_id, request, result, pending.parse.intent
        ):
            await self.proposals.create_from_match(replace(request, parsed=parsed))
            return None
        return await self.hand_to_operator(
            store_id, request_id, route_reason(result, pending.parse.intent)
        )


def route_reason(result: MatchResult, intent: str = "order") -> str:
    if intent == "remove":
        return ERROR_REMOVE_PENDING
    if result.route == "propose":
        return ERROR_PROPOSAL_PENDING
    if result.route == "chat":
        return ERROR_CHAT_MESSAGE
    if not result.lines or any(line.status == "unknown" for line in result.lines):
        return ERROR_UNKNOWN_ITEMS
    return ERROR_LOW_CONFIDENCE


def parse_item(data: Any) -> RequestedItem:
    qty = data.get("qty")
    return RequestedItem(
        str(data.get("phrase") or ""),
        None if qty is None else Decimal(str(qty)),
        data.get("unit"),
        data.get("note"),
    )


def parse_from_json(parsed: dict[str, Any]) -> ParseResult:
    return ParseResult(
        parsed.get("intent", "other"),
        tuple(parse_item(item) for item in parsed.get("items") or []),
        parsed.get("language"),
        str(parsed.get("parser") or "rule"),
        tuple(parse_item(item) for item in parsed.get("removed") or []),
        bool(parsed.get("confident", True)),
    )


def line_json(line: LineMatch) -> dict[str, Any]:
    return {
        "item": item_json(line.item),
        "status": line.status,
        "chosen": line.chosen,
        "qty": None if line.qty is None else str(line.qty),
        "notes": list(line.notes),
        "candidates": [
            {
                "product_id": c.product_id,
                "name_uz": c.name_uz,
                "name_ru": c.name_ru,
                "unit": c.unit,
                "step": str(c.step),
                "is_weighed": c.is_weighed,
                "price": c.price,
                "availability": c.availability.value,
                "score": str(c.score),
                "sources": list(c.sources),
            }
            for c in line.candidates
        ],
    }


async def ask_picker(
    picker: LlmProductPicker, language: str | None, line: LineMatch
) -> LlmPick | None:
    try:
        return await picker.pick(line.item.phrase, language, line.pool)
    except (LlmUnavailable, LlmRejected, TimeoutError) as error:
        LOG.warning(
            "voice product picker failed",
            extra={"provider": picker.name, "error": type(error).__name__},
        )
        return None


async def picked_lines(job: PendingMatch) -> list[LineMatch]:
    lines = list(job.result.lines)
    if job.picker is None:
        return lines
    asked = 0
    for index, line in enumerate(lines):
        if line.status != "unknown" or not line.pool or asked >= job.max_picks:
            continue
        asked += 1
        pick = await ask_picker(job.picker, job.parse.language, line)
        lines[index] = apply_pick(line, pick, job.pick_min, job.sure_base, job.sure_min)
    return lines


async def match_stage(
    service: Callable[[Any], VoiceAudioService],
    factory: Callable[[], AbstractAsyncContextManager[Any]],
    context: JobContext,
    request_id: str,
) -> None:
    try:
        async with factory() as session:
            job = await service(session).matching(context.store_id, request_id)
        if job is None:
            return
        lines = await picked_lines(job)
        async with factory() as session:
            notice = await service(session).save_match(context.store_id, request_id, job, lines)
    except Exception:
        async with factory() as session:
            last = context.attempt >= await service(session).max_attempts(context.store_id)
        if not last:
            raise
        async with factory() as session:
            notice = await service(session).hand_to_operator(
                context.store_id, request_id, ERROR_MATCH_FAILED
            )
    if notice is not None:
        await service(None).notify(notice)


def parsed_ready(request: VoiceRequest) -> bool:
    return bool(request.parsed) and "intent" in (request.parsed or {})


def transcript_confidence(request: VoiceRequest) -> str | None:
    value = (request.parsed or {}).get("transcript_confidence")
    return None if value is None else str(value)


def transcript_confidence_value(request: VoiceRequest) -> Decimal | None:
    value = transcript_confidence(request)
    return None if value is None else Decimal(value)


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
        await match_stage(service, factory, context, request_id)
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
        return
    await match_stage(service, factory, context, request_id)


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
    unheard = False
    if job.stt is not None:
        last = context.attempt >= job.max_attempts
        try:
            audio = await service(None).read_audio(job.request.audio_key or "")
            mime = job.request.mime_type or AUDIO_CONTENT_TYPE
            transcript = await job.stt.transcribe(audio, mime, job.hints, job.locale)
        except StoredAudioMissing:
            failure = ERROR_AUDIO_MISSING
        except SttNoSpeech:
            unheard = True
        except SttRejected:
            failure = ERROR_STT_REJECTED
        except AudioConversionFailed:
            failure = ERROR_AUDIO_CONVERSION
        except Exception:
            if not last:
                raise
            failure = ERROR_STT_FAILED
        else:
            unheard = not transcript.text.strip()
            if not unheard:
                async with factory() as session:
                    notice = await service(session).save_transcript(
                        context.store_id, request_id, transcript
                    )
                if notice is not None:
                    await service(None).notify(notice)
                await parse_stage(service, factory, context, request_id)
                return
    async with factory() as session:
        if unheard:
            notice = await service(session).discard_unheard(context.store_id, request_id)
        else:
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
        if pending.purged:
            async with factory() as session:
                notice = await service(session).hand_to_operator(
                    context.store_id, request_id, ERROR_AUDIO_MISSING
                )
            if notice is not None:
                await service(None).notify(notice)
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
