from collections.abc import Callable
from typing import Any

from app.core.clock import Clock
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage
from app.core.voice.intake import (
    SttSelector,
    VoiceAudioService,
    VoiceIntakeService,
    voice_process_handler,
)
from app.core.voice.stt import SpeechToText
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.audio.ffmpeg import FfmpegAudioConverter
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.voice import SqlVoiceHintRepo, SqlVoiceRequestRepo
from app.infra.stt.aisha import AishaSpeechToText
from app.infra.stt.elevenlabs import ElevenLabsSpeechToText

STT_ADAPTERS = {
    "elevenlabs": ElevenLabsSpeechToText.__name__,
    "aisha": AishaSpeechToText.__name__,
}


def voice_intake_factory(clock: Clock) -> Callable[..., VoiceIntakeService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, store_id: str) -> VoiceIntakeService:
        return VoiceIntakeService(
            SqlVoiceRequestRepo(session),
            SqlUserRepo(session),
            settings(session),
            JobsService(SqlJobRepo(session), clock),
            audit(session),
            clock,
            store_id,
        )

    return build


def blank(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip()


def stt_selector(override: SpeechToText | None = None) -> SttSelector:
    async def select(settings: SettingsService, store_id: str) -> SpeechToText | None:
        if override is not None:
            return override
        provider = await settings.get("voice.stt_provider", store_id)
        timeout = float(await settings.get("voice.stt_timeout_seconds", store_id))
        converter = FfmpegAudioConverter(
            timeout_seconds=float(await settings.get("voice.audio_timeout_seconds", store_id)),
            max_seconds=float(await settings.get("voice.max_seconds", store_id)) + 5,
        )
        if provider == "elevenlabs":
            key = await settings.get("voice.elevenlabs_api_key", store_id)
            if blank(key):
                return None
            return ElevenLabsSpeechToText(
                key.strip(),
                converter,
                model=await settings.get("voice.elevenlabs_model", store_id),
                timeout_seconds=timeout,
                auto_language=bool(await settings.get("voice.stt_auto_language", store_id)),
            )
        if provider == "aisha":
            key = await settings.get("voice.aisha_api_key", store_id)
            if blank(key):
                return None
            return AishaSpeechToText(key.strip(), converter, timeout_seconds=timeout)
        return None

    return select


def stt_adapters_state(environment: Any) -> str:
    keys = {"elevenlabs": "ELEVENLABS_API_KEY", "aisha": "AISHA_API_KEY"}
    parts = [
        f"{STT_ADAPTERS[p]} (key {'missing' if blank(environment.read(v)) else 'set'})"
        for p, v in keys.items()
    ]
    return "by voice.stt_provider: FakeSpeechToText (operator route), " + ", ".join(parts)


def voice_audio_factory(
    clock: Clock,
    messenger: Messenger,
    storage: FileStorage,
    stt: SpeechToText | None = None,
) -> Callable[[Any], VoiceAudioService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)
    select = stt_selector(stt)

    def build(session: Any) -> VoiceAudioService:
        return VoiceAudioService(
            SqlVoiceRequestRepo(session),
            SqlUserRepo(session),
            settings(session),
            storage,
            messenger,
            audit(session),
            clock,
            hints=SqlVoiceHintRepo(session),
            select_stt=select,
        )

    return build


def voice_process_job(
    clock: Clock, messenger: Messenger, storage: FileStorage, stt: SpeechToText | None = None
) -> Handler:
    return voice_process_handler(voice_audio_factory(clock, messenger, storage, stt))
