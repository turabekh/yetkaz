from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from app.core.clock import Clock
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_PROCESS, VOICE_STUCK_SWEEP, Handler
from app.core.jobs.service import JobsService
from app.core.settings.service import SettingsService
from app.core.voice.intake import OperatorNotice, VoiceAudioService, process_dedupe_key

STUCK_SCHEDULED_KEY = f"{VOICE_STUCK_SWEEP}:scheduled"
STUCK_INTERVAL = timedelta(minutes=10)
STUCK_BATCH = 200
ERROR_STUCK = "stuck"
# AI-CONTEXT: older stuck requests go to the operator silently; a day-late notice confuses.
MAX_STUCK_AGE = timedelta(hours=24)


@dataclass(frozen=True)
class StuckRequest:
    id: str
    requeued_at: datetime | None
    created_at: datetime


class StuckRepo(Protocol):
    async def stuck(self, store_id: str, cutoff: datetime, limit: int) -> list[StuckRequest]: ...

    async def mark_requeued(self, store_id: str, request_id: str, at: datetime) -> None: ...


@dataclass(frozen=True)
class StuckResult:
    requeued: list[str]
    handed_over: list[str]


@dataclass
class StuckSweepScheduler:
    jobs: JobsService
    clock: Clock

    async def ensure_next(self, store_id: str) -> datetime:
        run_at = self.clock.now() + STUCK_INTERVAL
        await self.jobs.enqueue(
            VOICE_STUCK_SWEEP,
            {"scheduled": True},
            store_id,
            run_at=run_at,
            dedupe_key=STUCK_SCHEDULED_KEY,
        )
        return run_at


@dataclass
class StuckSweep:
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]]
    repo: Callable[[Any], StuckRepo]
    settings: Callable[[Any], SettingsService]
    jobs: Callable[[Any], JobsService]
    audio: Callable[[Any], VoiceAudioService]
    clock: Clock
    batch: int = STUCK_BATCH

    async def run(self, store_id: str) -> StuckResult:
        requeued: list[str] = []
        handed: list[str] = []
        notices: list[OperatorNotice] = []
        async with self.unit_of_work() as session:
            minutes = int(await self.settings(session).get("voice.stuck_minutes", store_id))
            cutoff = self.clock.now() - timedelta(minutes=minutes)
            repo = self.repo(session)
            oldest = self.clock.now() - MAX_STUCK_AGE
            for request in await repo.stuck(store_id, cutoff, self.batch):
                if request.created_at < oldest:
                    await self.audio(session).hand_to_operator(store_id, request.id, ERROR_STUCK)
                    handed.append(request.id)
                    continue
                if request.requeued_at is None:
                    await self.jobs(session).enqueue(
                        VOICE_PROCESS,
                        {"request_id": request.id},
                        store_id,
                        dedupe_key=process_dedupe_key(request.id),
                    )
                    await repo.mark_requeued(store_id, request.id, self.clock.now())
                    requeued.append(request.id)
                    continue
                notice = await self.audio(session).hand_to_operator(
                    store_id, request.id, ERROR_STUCK
                )
                handed.append(request.id)
                if notice is not None:
                    notices.append(notice)
        for notice in notices:
            await self.audio(None).notify(notice)
        return StuckResult(requeued, handed)


def stuck_sweep_handler(
    sweep: Callable[[Callable[[], AbstractAsyncContextManager[Any]]], StuckSweep],
    scheduler: Callable[[Any], StuckSweepScheduler],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        async with factory() as session:
            await scheduler(session).ensure_next(context.store_id)
        await sweep(factory).run(context.store_id)

    return handle
