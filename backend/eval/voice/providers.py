from collections.abc import Callable, Mapping
from dataclasses import dataclass

from app.core.settings.registry import REGISTRY
from app.core.voice.audio import AudioConverter
from app.core.voice.stt import SpeechToText, Transcript
from app.infra.stt.aisha import AishaSpeechToText
from app.infra.stt.elevenlabs import ElevenLabsSpeechToText

KEY_VARS = {"elevenlabs": "ELEVENLABS_API_KEY", "aisha": "AISHA_API_KEY"}
PROVIDER_NAMES = ("fake", *KEY_VARS)


@dataclass
class ReferenceSpeechToText:
    converter: AudioConverter
    name: str = "fake"
    reference: str = ""

    def use(self, reference: str) -> None:
        self.reference = reference

    async def transcribe(
        self, audio: bytes, mime: str, hints: list[str], language: str | None
    ) -> Transcript:
        await self.converter.to_pcm16k(audio, mime)
        return Transcript(self.reference, language, None, self.name)


Builder = Callable[[str, AudioConverter], SpeechToText]


def build_elevenlabs(key: str, converter: AudioConverter) -> SpeechToText:
    return ElevenLabsSpeechToText(
        key, converter, model=str(REGISTRY["voice.elevenlabs_model"].default)
    )


def build_aisha(key: str, converter: AudioConverter) -> SpeechToText:
    return AishaSpeechToText(key, converter)


BUILDERS: dict[str, Builder] = {"elevenlabs": build_elevenlabs, "aisha": build_aisha}


def key_for(name: str, environ: Mapping[str, str]) -> str | None:
    value = environ.get(KEY_VARS[name], "")
    return value.strip() or None


def configured_providers(environ: Mapping[str, str]) -> list[str]:
    return ["fake", *(name for name in KEY_VARS if key_for(name, environ))]


def build_providers(
    wanted: list[str] | None,
    environ: Mapping[str, str],
    converter: AudioConverter,
    builders: Mapping[str, Builder] = BUILDERS,
) -> tuple[list[SpeechToText], list[str]]:
    names = wanted or configured_providers(environ)
    built: list[SpeechToText] = []
    skipped: list[str] = []
    for name in names:
        if name == "fake":
            built.append(ReferenceSpeechToText(converter))
            continue
        key = key_for(name, environ)
        if key is None:
            skipped.append(f"{name}: {KEY_VARS[name]} is not set")
            continue
        built.append(builders[name](key, converter))
    return built, skipped
