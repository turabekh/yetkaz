import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.inventory.alerts import next_daily_run
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_RETENTION, Handler
from app.core.jobs.service import JobsService
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage

LOG = logging.getLogger(__name__)
RETENTION_SCHEDULED_KEY = f"{VOICE_RETENTION}:scheduled"
RETENTION_BATCH = 200


@dataclass(frozen=True)
class StoredAudio:
    id: str
    audio_key: str
    created_at: datetime


class RetentionRepo(Protocol):
    async def audio_older_than(
        self,
        store_id: str,
        cutoff: datetime,
        after: tuple[datetime, str] | None,
        limit: int,
    ) -> list[StoredAudio]: ...

    async def mark_audio_deleted(self, store_id: str, ids: list[str], at: datetime) -> int: ...


@dataclass(frozen=True)
class RetentionResult:
    purged: int
    failed: int
    cutoff: datetime


@dataclass
class VoiceRetentionScheduler:
    jobs: JobsService
    settings: SettingsService
    clock: Clock

    async def ensure_daily(self, store_id: str) -> datetime:
        at = await self.settings.get("voice.retention_time", store_id)
        run_at = next_daily_run(self.clock.now(), at)
        await self.jobs.enqueue(
            VOICE_RETENTION,
            {"scheduled": True},
            store_id,
            run_at=run_at,
            dedupe_key=RETENTION_SCHEDULED_KEY,
        )
        return run_at


@dataclass
class VoiceRetention:
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]]
    repo: Callable[[Any], RetentionRepo]
    settings: Callable[[Any], SettingsService]
    audit: Callable[[Any], AuditService]
    storage: FileStorage
    clock: Clock
    batch: int = RETENTION_BATCH

    async def run(self, store_id: str) -> RetentionResult:
        async with self.unit_of_work() as session:
            days = int(await self.settings(session).get("voice.retention_days", store_id))
        cutoff = self.clock.now() - timedelta(days=days)
        purged = 0
        failed = 0
        after: tuple[datetime, str] | None = None
        while True:
            async with self.unit_of_work() as session:
                rows = await self.repo(session).audio_older_than(
                    store_id, cutoff, after, self.batch
                )
            if not rows:
                break
            deleted: list[str] = []
            for row in rows:
                try:
                    await self.storage.delete(row.audio_key)
                except Exception as error:
                    LOG.warning(
                        "voice audio delete failed request=%s error=%s",
                        row.id,
                        type(error).__name__,
                    )
                    failed += 1
                    continue
                deleted.append(row.id)
            if deleted:
                async with self.unit_of_work() as session:
                    purged += await self.repo(session).mark_audio_deleted(
                        store_id, deleted, self.clock.now()
                    )
            after = (rows[-1].created_at, rows[-1].id)
            if len(rows) < self.batch:
                break
        async with self.unit_of_work() as session:
            await self.audit(session).record(
                "voice.audio_purged",
                "store",
                store_id,
                after={
                    "count": purged,
                    "failed": failed,
                    "retention_days": days,
                    "cutoff": cutoff.isoformat(),
                },
                store_id=store_id,
                actor_id=None,
            )
        return RetentionResult(purged, failed, cutoff)


def voice_retention_handler(
    retention: Callable[[Callable[[], AbstractAsyncContextManager[Any]]], VoiceRetention],
    scheduler: Callable[[Any], VoiceRetentionScheduler],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        async with factory() as session:
            await scheduler(session).ensure_daily(context.store_id)
        await retention(factory).run(context.store_id)

    return handle
