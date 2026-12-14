import httpx

from app.core.voice.audio import AudioConverter
from app.core.voice.stt import SttNoSpeech, Transcript
from app.infra.stt.http import post

AISHA_URL = "https://back.aisha.group/api/v1/stt/post/"
LANGUAGES = ("uz", "ru")


class AishaSpeechToText:
    name = "aisha"

    def __init__(
        self,
        api_key: str,
        converter: AudioConverter,
        *,
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._converter = converter
        self._timeout = timeout_seconds
        self._transport = transport

    def __repr__(self) -> str:
        return "AishaSpeechToText()"

    async def transcribe(
        self, audio: bytes, mime: str, hints: list[str], language: str | None
    ) -> Transcript:
        wav = await self._converter.to_wav16k(audio, mime)
        code = language if language in LANGUAGES else "uz"
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            body = await post(
                self.name,
                client,
                AISHA_URL,
                {"X-Api-Key": self._api_key},
                {"language": code},
                {"audio": ("voice.wav", wav, "audio/wav")},
            )
        text = str(body.get("transcript") or "").strip()
        if not text:
            raise SttNoSpeech(message="aisha returned no text.")
        return Transcript(text=text, language=code, confidence=None, provider=self.name)
