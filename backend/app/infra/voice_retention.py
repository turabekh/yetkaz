from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from app.core.clock import Clock
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.storage.ports import FileStorage
from app.core.voice.retention import (
    VoiceRetention,
    VoiceRetentionScheduler,
    voice_retention_handler,
)
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.voice import SqlRetentionRepo


def voice_retention_scheduler_factory(clock: Clock) -> Callable[..., VoiceRetentionScheduler]:
    settings = settings_service_factory(clock)

    def build(session: Any) -> VoiceRetentionScheduler:
        return VoiceRetentionScheduler(
            JobsService(SqlJobRepo(session), clock), settings(session), clock
        )

    return build


def voice_retention_factory(
    clock: Clock, storage: FileStorage
) -> Callable[[Callable[[], AbstractAsyncContextManager[Any]]], VoiceRetention]:
    settings = settings_service_factory(clock)
    audit = audit_service_factory(clock)

    def build(unit_of_work: Callable[[], AbstractAsyncContextManager[Any]]) -> VoiceRetention:
        return VoiceRetention(
            unit_of_work=unit_of_work,
            repo=SqlRetentionRepo,
            settings=lambda session: settings(session),
            audit=lambda session: audit(session),
            storage=storage,
            clock=clock,
        )

    return build


def voice_retention_job(clock: Clock, storage: FileStorage) -> Handler:
    return voice_retention_handler(
        voice_retention_factory(clock, storage), voice_retention_scheduler_factory(clock)
    )
