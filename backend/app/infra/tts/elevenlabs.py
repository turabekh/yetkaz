import logging

import httpx

from app.core.voice.readback import SpokenAudio, TtsUnavailable

ELEVENLABS_TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech"
OUTPUT_FORMAT = "mp3_44100_64"
MAX_CHARS = 1200

log = logging.getLogger("app.tts")


class ElevenLabsTextToSpeech:
    name = "elevenlabs"

    def __init__(
        self,
        api_key: str,
        *,
        voice: str,
        model: str = "eleven_v3",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._voice = voice
        self._model = model
        self._timeout = timeout_seconds
        self._transport = transport

    def __repr__(self) -> str:
        return f"ElevenLabsTextToSpeech(model={self._model!r})"

    async def speak(self, text: str, language: str) -> SpokenAudio:
        url = f"{ELEVENLABS_TTS_URL}/{self._voice}"
        body = {"text": text[:MAX_CHARS], "model_id": self._model}
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    url,
                    params={"output_format": OUTPUT_FORMAT},
                    headers={"xi-api-key": self._api_key},
                    json=body,
                )
        except httpx.HTTPError:
            log.warning("tts provider unreachable", extra={"provider": self.name})
            raise TtsUnavailable() from None
        if response.status_code >= 400 or not response.content:
            log.warning(
                "tts provider refused",
                extra={"provider": self.name, "status": response.status_code},
            )
            raise TtsUnavailable()
        return SpokenAudio(response.content, "audio/mpeg")
