from dataclasses import dataclass
from typing import Protocol

from app.core.errors import DomainError


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None
    confidence: float | None
    provider: str


class SpeechToText(Protocol):
    name: str

    async def transcribe(
        self, audio: bytes, mime: str, hints: list[str], language: str | None
    ) -> Transcript: ...


class SttUnavailable(DomainError):
    code = "voice.stt_unavailable"
    status = 503
    default_message = "Speech-to-text is temporarily unavailable."


class SttRejected(DomainError):
    code = "voice.stt_rejected"
    status = 422
    default_message = "Speech-to-text could not transcribe this audio."


class SttNoSpeech(SttRejected):
    default_message = "No speech was recognised in this audio."
