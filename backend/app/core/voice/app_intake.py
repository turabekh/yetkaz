from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.flags.service import FlagsService
from app.core.ids import new_id
from app.core.jobs.registry import VOICE_PROCESS
from app.core.jobs.service import JobsService
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage
from app.core.voice.entities import VoiceRequest, VoiceStatus
from app.core.voice.errors import (
    VoiceAppOff,
    VoiceAudioInvalid,
    VoiceBadFormat,
    VoiceIdempotencyInvalid,
    VoiceRequestNotFound,
    VoiceTooLarge,
    VoiceTooLong,
    VoiceTooMany,
    VoiceTooShort,
)
from app.core.voice.intake import process_dedupe_key
from app.core.voice.ports import VoiceRequestRepo
from app.core.voice.proposals import ProposalService, ProposalView

APP_ENABLED_KEY = "voice.app_enabled"
APP_CHANNEL = "app"
MIN_DURATION_MS = 500
MAX_IDEMPOTENCY_KEY = 64
ACTIVE_STATUSES = frozenset(
    {VoiceStatus.RECEIVED, VoiceStatus.TRANSCRIBED, VoiceStatus.NEEDS_OPERATOR}
)
MIME_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/mpeg": "mp3",
}


def base_mime(mime: str) -> str:
    return mime.split(";", 1)[0].strip().lower()


def mp3_start(data: bytes) -> bool:
    return data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)


def aac_start(data: bytes) -> bool:
    return len(data) > 1 and data[0] == 0xFF and data[1] & 0xF0 == 0xF0


MAGIC_CHECKS = {
    "audio/webm": lambda data: data[:4] == b"\x1a\x45\xdf\xa3",
    "audio/ogg": lambda data: data[:4] == b"OggS",
    "audio/mp4": lambda data: data[4:8] == b"ftyp",
    "audio/aac": aac_start,
    "audio/mpeg": mp3_start,
}


def audio_matches(mime: str, data: bytes) -> bool:
    return bool(MAGIC_CHECKS[mime](data))


def clean_key(raw: str | None) -> str | None:
    key = (raw or "").strip()
    if len(key) > MAX_IDEMPOTENCY_KEY:
        raise VoiceIdempotencyInvalid(fields={"max_chars": str(MAX_IDEMPOTENCY_KEY)})
    return key or None


def app_audio_key(store_id: str, request_id: str, mime: str) -> str:
    return f"voice/{store_id}/{request_id}.{MIME_EXTENSIONS[mime]}"


@dataclass(frozen=True)
class AppUpload:
    data: bytes
    mime: str
    duration_ms: int
    idempotency_key: str | None = None


@dataclass(frozen=True)
class AppRequestView:
    request: VoiceRequest
    proposal: ProposalView | None


@dataclass
class AppVoiceService:
    repo: VoiceRequestRepo
    settings: SettingsService
    jobs: JobsService
    audit: AuditService
    storage: FileStorage
    clock: Clock
    proposals: ProposalService
    lookup: Any
    flags: FlagsService

    async def precheck(
        self, store_id: str, user_id: str, size: int | None, raw_key: str | None
    ) -> VoiceRequest | None:
        if not await self.flags.is_on("voice.orders", store_id):
            raise VoiceAppOff()
        if not bool(await self.settings.get(APP_ENABLED_KEY, store_id)):
            raise VoiceAppOff()
        key = clean_key(raw_key)
        if key is not None:
            existing = await self.repo.by_idempotency(store_id, user_id, key)
            if existing is not None:
                return existing
        max_bytes = int(await self.settings.get("voice.max_bytes", store_id))
        if size is not None and size > max_bytes:
            raise VoiceTooLarge(fields={"max_bytes": str(max_bytes)})
        limit = int(await self.settings.get("voice.max_per_hour", store_id))
        since = self.clock.now() - timedelta(hours=1)
        if await self.repo.count_since(store_id, user_id, since) >= limit:
            raise VoiceTooMany(fields={"max_per_hour": str(limit)})
        return None

    async def submit(self, store_id: str, user_id: str, upload: AppUpload) -> VoiceRequest:
        existing = await self.precheck(store_id, user_id, None, upload.idempotency_key)
        if existing is not None:
            return existing
        key = clean_key(upload.idempotency_key)
        mime = base_mime(upload.mime)
        if mime not in MIME_EXTENSIONS:
            raise VoiceBadFormat(fields={"mime": mime})
        if not upload.data:
            raise VoiceTooShort(fields={"min_ms": str(MIN_DURATION_MS)})
        max_bytes = int(await self.settings.get("voice.max_bytes", store_id))
        if len(upload.data) > max_bytes:
            raise VoiceTooLarge(fields={"max_bytes": str(max_bytes)})
        if upload.duration_ms < MIN_DURATION_MS:
            raise VoiceTooShort(fields={"min_ms": str(MIN_DURATION_MS)})
        max_seconds = int(await self.settings.get("voice.max_seconds", store_id))
        if upload.duration_ms > max_seconds * 1000:
            raise VoiceTooLong(fields={"max_seconds": str(max_seconds)})
        if not audio_matches(mime, upload.data):
            raise VoiceAudioInvalid(fields={"mime": mime})
        request_id = new_id()
        audio = app_audio_key(store_id, request_id, mime)
        now = self.clock.now()
        request = VoiceRequest(
            id=request_id,
            store_id=store_id,
            user_id=user_id,
            telegram_chat_id=None,
            telegram_message_id=None,
            telegram_file_id=None,
            telegram_file_unique_id=None,
            duration_seconds=(upload.duration_ms + 999) // 1000,
            status=VoiceStatus.RECEIVED,
            created_at=now,
            updated_at=now,
            mime_type=mime,
            size_bytes=len(upload.data),
            audio_key=audio,
            channel=APP_CHANNEL,
            idempotency_key=key,
        )
        if not await self.repo.add_once(request):
            raced = await self.repo.by_idempotency(store_id, user_id, key or "")
            if raced is None:
                raise RuntimeError("voice request vanished")
            return raced
        await self.storage.put(audio, upload.data, mime)
        await self.jobs.enqueue(
            VOICE_PROCESS,
            {"request_id": request.id},
            store_id,
            dedupe_key=process_dedupe_key(request.id),
        )
        await self.audit.record(
            "voice.received",
            "voice_request",
            request.id,
            after={
                "channel": APP_CHANNEL,
                "duration_seconds": request.duration_seconds,
                "size_bytes": request.size_bytes,
                "status": request.status.value,
            },
            store_id=store_id,
            actor_id=user_id,
        )
        return request

    async def owned(self, store_id: str, user_id: str, request_id: str) -> VoiceRequest:
        request = await self.repo.get(store_id, request_id)
        if request is None or request.user_id != user_id:
            raise VoiceRequestNotFound()
        return request

    async def show(
        self, store_id: str, user_id: str, request_id: str, locale: str
    ) -> AppRequestView:
        request = await self.owned(store_id, user_id, request_id)
        proposal_id = await self.lookup.for_request(store_id, request.id)
        if proposal_id is None:
            return AppRequestView(request, None)
        view = await self.proposals.view(store_id, proposal_id, locale)
        return AppRequestView(request, view)

    async def current(self, store_id: str, user_id: str, locale: str) -> AppRequestView | None:
        latest = await self.repo.latest_for_channel(store_id, user_id, APP_CHANNEL)
        if latest is not None and latest.status in ACTIVE_STATUSES:
            return await self.show(store_id, user_id, latest.id, locale)
        proposal = await self.proposals.open_for(store_id, user_id, APP_CHANNEL)
        if proposal is None:
            return None
        request_id = (proposal.merged_request_ids or (proposal.voice_request_id,))[-1]
        return await self.show(store_id, user_id, request_id, locale)
