from dataclasses import dataclass, field

from app.core.voice.readback import SpokenAudio
from app.core.voice.stt import Transcript


@dataclass
class SttCall:
    audio: bytes
    mime: str
    hints: list[str]
    language: str | None


@dataclass
class FakeSpeechToText:
    name: str = "fake"
    script: list[Transcript | Exception] = field(default_factory=list)
    calls: list[SttCall] = field(default_factory=list)

    def next_text(self, text: str, language: str | None = "uz", confidence: float | None = 0.9):
        self.script.append(Transcript(text, language, confidence, self.name))

    def next_error(self, error: Exception) -> None:
        self.script.append(error)

    async def transcribe(
        self, audio: bytes, mime: str, hints: list[str], language: str | None
    ) -> Transcript:
        self.calls.append(SttCall(audio, mime, list(hints), language))
        if not self.script:
            return Transcript("", language, None, self.name)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@dataclass
class FakeAudioConverter:
    calls: list[tuple[str, bytes]] = field(default_factory=list)
    fail_with: Exception | None = None

    async def to_pcm16k(self, audio: bytes, mime: str = "audio/ogg") -> bytes:
        return self._convert("pcm", audio)

    async def to_wav16k(self, audio: bytes, mime: str = "audio/ogg") -> bytes:
        return self._convert("wav", audio)

    def _convert(self, kind: str, audio: bytes) -> bytes:
        self.calls.append((kind, audio))
        if self.fail_with is not None:
            raise self.fail_with
        return kind.encode() + b":" + audio


@dataclass
class FakeTextToSpeech:
    name: str = "fake"
    audio: bytes = b"ID3-fake-speech"
    spoken: list[tuple[str, str]] = field(default_factory=list)

    async def speak(self, text: str, language: str) -> SpokenAudio:
        self.spoken.append((text, language))
        return SpokenAudio(self.audio, "audio/mpeg")
