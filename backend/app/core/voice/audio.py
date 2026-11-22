from typing import Protocol

from app.core.errors import DomainError


class AudioConverter(Protocol):
    async def to_pcm16k(self, audio: bytes, mime: str = "audio/ogg") -> bytes: ...

    async def to_wav16k(self, audio: bytes, mime: str = "audio/ogg") -> bytes: ...


class AudioConversionFailed(DomainError):
    code = "voice.audio_conversion_failed"
    status = 422
    default_message = "The voice message audio could not be converted."
