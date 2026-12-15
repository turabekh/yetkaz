from collections.abc import Callable
from typing import Any

from app.core.clock import Clock
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage
from app.core.voice.intake import (
    LlmSelector,
    PickerSelector,
    SttSelector,
    VoiceAudioService,
    VoiceIntakeService,
    voice_process_handler,
)
from app.core.voice.matching import CatalogMatcher, LlmProductPicker
from app.core.voice.parsing import LlmOrderParser
from app.core.voice.readback import TextToSpeech, TtsSelector
from app.core.voice.stt import SpeechToText
from app.infra.accounts import (
    audit_service_factory,
    flags_service_factory,
    settings_service_factory,
)
from app.infra.audio.ffmpeg import FfmpegAudioConverter
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.voice import SqlVoiceHintRepo, SqlVoiceRequestRepo
from app.infra.db.repos.voice_matching import SqlCandidateRepo
from app.infra.db.repos.voice_proposals import SqlProposalRepo
from app.infra.inventory import inventory_service_factory
from app.infra.llm.anthropic import (
    DEFAULT_LLM_MODEL,
    AnthropicOrderParser,
    AnthropicProductPicker,
)
from app.infra.stt.aisha import AishaSpeechToText
from app.infra.stt.elevenlabs import ElevenLabsSpeechToText
from app.infra.tts.elevenlabs import ElevenLabsTextToSpeech

STT_ADAPTERS = {
    "elevenlabs": ElevenLabsSpeechToText.__name__,
    "aisha": AishaSpeechToText.__name__,
}


def voice_intake_factory(clock: Clock) -> Callable[..., VoiceIntakeService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)
    flags = flags_service_factory(clock)

    def build(session: Any, store_id: str) -> VoiceIntakeService:
        return VoiceIntakeService(
            SqlVoiceRequestRepo(session),
            SqlUserRepo(session),
            settings(session),
            JobsService(SqlJobRepo(session), clock),
            audit(session),
            clock,
            store_id,
            flags(session),
            SqlProposalRepo(session),
        )

    return build


def catalog_matcher_factory(clock: Clock) -> Callable[..., CatalogMatcher]:
    settings = settings_service_factory(clock)
    inventory = inventory_service_factory(clock)

    def build(session: Any) -> CatalogMatcher:
        return CatalogMatcher(
            repo=SqlCandidateRepo(session),
            inventory=inventory(session),
            settings=settings(session),
            clock=clock,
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


def tts_selector(override: TextToSpeech | None = None) -> TtsSelector:
    async def select(settings: SettingsService, store_id: str) -> TextToSpeech | None:
        if override is not None:
            return override
        if await settings.get("voice.tts_provider", store_id) != "elevenlabs":
            return None
        key = await settings.get("voice.elevenlabs_api_key", store_id)
        voice = await settings.get("voice.tts_voice", store_id)
        if blank(key) or blank(voice):
            return None
        return ElevenLabsTextToSpeech(
            key.strip(),
            voice=voice.strip(),
            model=await settings.get("voice.tts_model", store_id),
            timeout_seconds=float(await settings.get("voice.stt_timeout_seconds", store_id)),
        )

    return select


def llm_selector(override: LlmOrderParser | None = None) -> LlmSelector:
    async def select(settings: SettingsService, store_id: str) -> LlmOrderParser | None:
        if override is not None:
            return override
        if await settings.get("voice.llm_provider", store_id) != "anthropic":
            return None
        key = await settings.get("voice.anthropic_api_key", store_id)
        if blank(key):
            return None
        return AnthropicOrderParser(
            key.strip(),
            model=await settings.get("voice.llm_model", store_id),
            effort=await settings.get("voice.llm_effort", store_id),
            timeout_seconds=float(await settings.get("voice.llm_timeout_seconds", store_id)),
        )

    return select


def picker_selector(override: LlmProductPicker | None = None) -> PickerSelector:
    async def select(settings: SettingsService, store_id: str) -> LlmProductPicker | None:
        if override is not None:
            return override
        if await settings.get("voice.llm_provider", store_id) != "anthropic":
            return None
        key = await settings.get("voice.anthropic_api_key", store_id)
        if blank(key):
            return None
        return AnthropicProductPicker(
            key.strip(),
            model=await settings.get("voice.llm_model", store_id),
            effort=await settings.get("voice.llm_effort", store_id),
            timeout_seconds=float(await settings.get("voice.llm_timeout_seconds", store_id)),
        )

    return select


def stt_adapters_state(environment: Any) -> str:
    keys = {"elevenlabs": "ELEVENLABS_API_KEY", "aisha": "AISHA_API_KEY"}
    parts = [
        f"{STT_ADAPTERS[p]} (key {'missing' if blank(environment.read(v)) else 'set'})"
        for p, v in keys.items()
    ]
    return "by voice.stt_provider: FakeSpeechToText (operator route), " + ", ".join(parts)


def llm_adapters_state(environment: Any) -> str:
    key = "missing" if blank(environment.read("ANTHROPIC_API_KEY")) else "set"
    return (
        "by voice.llm_provider: FakeLlmOrderParser (rule parser only), "
        f"{AnthropicOrderParser.__name__} (key {key}, model by voice.llm_model, "
        f"default {DEFAULT_LLM_MODEL})"
    )


def voice_audio_factory(
    clock: Clock,
    messenger: Messenger,
    storage: FileStorage,
    stt: SpeechToText | None = None,
    llm: LlmOrderParser | None = None,
    picker: LlmProductPicker | None = None,
) -> Callable[[Any], VoiceAudioService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)
    select = stt_selector(stt)
    select_llm = llm_selector(llm)
    select_picker = picker_selector(picker)
    matcher = catalog_matcher_factory(clock)
    # AI-CONTEXT: local import breaks the cycle with app.infra.voice_proposals; keep it here.
    from app.infra.voice_proposals import proposal_service_factory

    proposals = proposal_service_factory(clock)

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
            select_llm=select_llm,
            matcher=matcher(session),
            select_picker=select_picker,
            proposals=proposals(session),
            jobs=JobsService(SqlJobRepo(session), clock),
        )

    return build


def voice_process_job(
    clock: Clock,
    messenger: Messenger,
    storage: FileStorage,
    stt: SpeechToText | None = None,
    llm: LlmOrderParser | None = None,
    picker: LlmProductPicker | None = None,
) -> Handler:
    return voice_process_handler(voice_audio_factory(clock, messenger, storage, stt, llm, picker))
