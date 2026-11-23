from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from app.core.clock import Clock
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.storage.ports import FileStorage
from app.core.voice.stuck import StuckSweep, StuckSweepScheduler, stuck_sweep_handler
from app.infra.accounts import settings_service_factory
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.voice import SqlStuckRepo
from app.infra.voice import voice_audio_factory


def stuck_sweep_scheduler_factory(clock: Clock) -> Callable[..., StuckSweepScheduler]:
    def build(session: Any) -> StuckSweepScheduler:
        return StuckSweepScheduler(JobsService(SqlJobRepo(session), clock), clock)

    return build


def stuck_sweep_factory(
    clock: Clock, messenger: Messenger, storage: FileStorage
) -> Callable[[Callable[[], AbstractAsyncContextManager[Any]]], StuckSweep]:
    settings = settings_service_factory(clock)
    audio = voice_audio_factory(clock, messenger, storage)

    def build(unit_of_work: Callable[[], AbstractAsyncContextManager[Any]]) -> StuckSweep:
        return StuckSweep(
            unit_of_work=unit_of_work,
            repo=SqlStuckRepo,
            settings=lambda session: settings(session),
            jobs=lambda session: JobsService(SqlJobRepo(session), clock),
            audio=audio,
            clock=clock,
        )

    return build


def stuck_sweep_job(clock: Clock, messenger: Messenger, storage: FileStorage) -> Handler:
    return stuck_sweep_handler(
        stuck_sweep_factory(clock, messenger, storage), stuck_sweep_scheduler_factory(clock)
    )
