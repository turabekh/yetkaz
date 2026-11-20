from collections.abc import Callable
from typing import Any

from app.core.clock import Clock
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.storage.ports import FileStorage
from app.core.voice.intake import VoiceAudioService, VoiceIntakeService, voice_process_handler
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.voice import SqlVoiceRequestRepo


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


def voice_audio_factory(
    clock: Clock, messenger: Messenger, storage: FileStorage
) -> Callable[[Any], VoiceAudioService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any) -> VoiceAudioService:
        return VoiceAudioService(
            SqlVoiceRequestRepo(session),
            SqlUserRepo(session),
            settings(session),
            storage,
            messenger,
            audit(session),
            clock,
        )

    return build


def voice_process_job(clock: Clock, messenger: Messenger, storage: FileStorage) -> Handler:
    return voice_process_handler(voice_audio_factory(clock, messenger, storage))
