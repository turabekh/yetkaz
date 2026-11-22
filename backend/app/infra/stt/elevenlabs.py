import math
from typing import Any

import httpx

from app.core.voice.audio import AudioConverter
from app.core.voice.stt import SttRejected, Transcript
from app.infra.stt.http import post

ELEVENLABS_URL = "https://api.elevenlabs.io/v1/speech-to-text"
LANGUAGE_CODES = {"uz": "uzb", "ru": "rus"}
LOCALES = {v: k for k, v in LANGUAGE_CODES.items()}
KEYTERM_MODELS = frozenset({"scribe_v2"})
MAX_KEYTERMS = 1000
MAX_KEYTERM_CHARS = 50


def keyterms(hints: list[str]) -> list[str]:
    seen: set[str] = set()
    terms: list[str] = []
    for hint in hints:
        term = " ".join(hint.split())
        if not term or len(term) > MAX_KEYTERM_CHARS or term.casefold() in seen:
            continue
        seen.add(term.casefold())
        terms.append(term)
        if len(terms) == MAX_KEYTERMS:
            break
    return terms


class ElevenLabsSpeechToText:
    name = "elevenlabs"

    def __init__(
        self,
        api_key: str,
        converter: AudioConverter,
        *,
        model: str = "scribe_v2",
        timeout_seconds: float = 30.0,
        auto_language: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._converter = converter
        self._model = model
        self._timeout = timeout_seconds
        self._auto_language = auto_language
        self._transport = transport

    def __repr__(self) -> str:
        return f"ElevenLabsSpeechToText(model={self._model!r})"

    async def transcribe(
        self, audio: bytes, mime: str, hints: list[str], language: str | None
    ) -> Transcript:
        pcm = await self._converter.to_pcm16k(audio, mime)
        data: dict[str, str | list[str]] = {
            "model_id": self._model,
            "file_format": "pcm_s16le_16",
            "tag_audio_events": "false",
        }
        code = None if self._auto_language else LANGUAGE_CODES.get(language or "")
        if code:
            data["language_code"] = code
        terms = keyterms(hints) if self._model in KEYTERM_MODELS else []
        if terms:
            data["keyterms"] = terms
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            body = await post(
                self.name,
                client,
                ELEVENLABS_URL,
                {"xi-api-key": self._api_key},
                data,
                {"file": ("voice.pcm", pcm, "application/octet-stream")},
            )
        text = str(body.get("text") or "").strip()
        if not text:
            raise SttRejected(message="elevenlabs returned no text.")
        detected = body.get("language_code") or code
        return Transcript(
            text=text,
            language=LOCALES.get(str(detected), str(detected)) if detected else None,
            confidence=word_confidence(body.get("words")),
            provider=self.name,
        )


def word_confidence(words: Any) -> float | None:
    if not isinstance(words, list):
        return None
    probabilities = [
        math.exp(word["logprob"])
        for word in words
        if isinstance(word, dict)
        and word.get("type") == "word"
        and isinstance(word.get("logprob"), int | float)
        and not isinstance(word.get("logprob"), bool)
        and math.isfinite(word["logprob"])
    ]
    if not probabilities:
        return None
    return min(sum(probabilities) / len(probabilities), 1.0)
