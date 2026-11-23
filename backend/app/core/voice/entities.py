from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any


class VoiceStatus(StrEnum):
    RECEIVED = "received"
    TRANSCRIBED = "transcribed"
    PROPOSED = "proposed"
    NEEDS_OPERATOR = "needs_operator"
    CONFIRMED = "confirmed"
    DISCARDED = "discarded"


@dataclass(frozen=True)
class TelegramSender:
    telegram_id: int
    full_name: str | None = None
    language_code: str | None = None


@dataclass(frozen=True)
class VoiceMessage:
    chat_id: int
    message_id: int
    file_id: str
    file_unique_id: str
    duration_seconds: int
    mime_type: str | None = None
    size_bytes: int | None = None


@dataclass(frozen=True)
class VoiceRequest:
    id: str
    store_id: str
    user_id: str
    telegram_chat_id: int | None
    telegram_message_id: int | None
    telegram_file_id: str | None
    telegram_file_unique_id: str | None
    duration_seconds: int | None
    status: VoiceStatus
    created_at: datetime
    updated_at: datetime
    mime_type: str | None = None
    size_bytes: int | None = None
    audio_key: str | None = None
    provider: str | None = None
    transcript: str | None = None
    transcript_language: str | None = None
    parsed: dict[str, Any] | None = None
    confidence: Decimal | None = None
    error: str | None = None
    operator_id: str | None = None
    cart_id: str | None = None
    kind: str = "voice"
    channel: str = "telegram"
    idempotency_key: str | None = None
    audio_deleted_at: datetime | None = None


@dataclass(frozen=True)
class IntakeResult:
    request: VoiceRequest
    created: bool
    locale: str
    follow_up: bool = False


@dataclass(frozen=True)
class TextMessage:
    chat_id: int
    message_id: int
    text: str
