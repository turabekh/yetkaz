import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.core.clock import Clock
from app.core.ids import new_id
from app.core.jobs.entities import Job, JobContext, JobStatus, WorkerHeartbeat
from app.core.jobs.errors import UnknownJobKind
from app.core.jobs.ports import HeartbeatRepo, JobRepo
from app.core.jobs.registry import HANDLERS, PERIODIC_KINDS, Handler
from app.core.settings.ports import EnvironmentSource
from app.core.settings.registry import REGISTRY
from app.core.settings.service import SettingsService

MAX_ERROR_LENGTH = 2000
ERROR_PAUSE_SECONDS = 5
STALE_POLLS = 3
MIN_STALE_SECONDS = 10
MIN_MASKED_SECRET_LENGTH = 8
SECRET_MASK = "***"
LOCK_EXPIRED = "lock expired"
HEARTBEAT_RETENTION = timedelta(days=1)
ENSURE_PERIODIC_SECONDS = 60

logger = logging.getLogger("app.worker")


def secret_values(environment: EnvironmentSource) -> tuple[str, ...]:
    values = (environment.read(d.env_var) for d in REGISTRY.values() if d.secret and d.env_var)
    found = {str(v) for v in values if v and len(str(v)) >= MIN_MASKED_SECRET_LENGTH}
    return tuple(sorted(found, key=len, reverse=True))


def describe(error: BaseException, secrets: Iterable[str] = ()) -> str:
    text = f"{type(error).__name__}: {error}"
    for value in secrets:
        text = text.replace(value, SECRET_MASK)
    return text[:MAX_ERROR_LENGTH]


def backoff_seconds(attempt: int, base: int, cap: int) -> int:
    return min(cap, base * 2 ** max(attempt - 1, 0))


def worker_status(heartbeat: WorkerHeartbeat | None, now: datetime) -> str:
    if heartbeat is None:
        return "absent"
    allowed = max(STALE_POLLS * heartbeat.poll_seconds, MIN_STALE_SECONDS)
    return "ok" if (now - heartbeat.last_seen).total_seconds() <= allowed else "stale"


@dataclass
class JobsService:
    repo: JobRepo
    clock: Clock
    handlers: dict[str, Handler] = field(default_factory=lambda: HANDLERS)

    async def enqueue(
        self,
        kind: str,
        payload: dict[str, Any],
        store_id: str,
        run_at: datetime | None = None,
        dedupe_key: str | None = None,
    ) -> Job | None:
        if kind not in self.handlers:
            raise UnknownJobKind(fields={"kind": "unknown"})
        now = self.clock.now()
        job = Job(
            new_id(),
            store_id,
            kind,
            dict(payload),
            JobStatus.QUEUED,
            0,
            run_at or now,
            now,
            dedupe_key=dedupe_key,
        )
        if dedupe_key is None:
            await self.repo.add(job)
            return job
        return job if await self.repo.add_once(job) else None


@dataclass
class Worker:
    worker_id: str
    version: str
    clock: Clock
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]]
    jobs: Callable[[Any], JobRepo]
    heartbeats: Callable[[Any], HeartbeatRepo]
    settings: Callable[[Any], SettingsService]
    resolve_store: Callable[[Any], Awaitable[str | None]] | None = None
    handlers: dict[str, Handler] = field(default_factory=lambda: HANDLERS)
    error_pause_seconds: float = ERROR_PAUSE_SECONDS
    stopping: asyncio.Event = field(default_factory=asyncio.Event)
    store_id: str | None = None
    secrets: tuple[str, ...] = ()
    lock_refresh_seconds: float | None = None
    pruned: bool = False
    ensure_periodic: Callable[[Any], Awaitable[None]] | None = None
    ensure_seconds: float = ENSURE_PERIODIC_SECONDS
    ensured_at: datetime | None = None
    store_active: Callable[[Any, str], Awaitable[bool]] | None = None
    poll_seconds: int = field(
        default_factory=lambda: REGISTRY["system.worker_poll_seconds"].default
    )

    def stop(self) -> None:
        self.stopping.set()

    def describe(self, failure: BaseException) -> str:
        return describe(failure, self.secrets)

    async def run_once(self) -> int:
        async with self.unit_of_work() as session:
            now = self.clock.now()
            if self.ensure_periodic is not None and self.ensure_due(now):
                await self.ensure_periodic(session)
                self.ensured_at = now
            if self.store_id is None and self.resolve_store is not None:
                self.store_id = await self.resolve_store(session)
            self.poll_seconds = await self.tuning(session, "system.worker_poll_seconds")
            timeout = await self.tuning(session, "system.job_lock_timeout_seconds")
            max_attempts = await self.tuning(session, "system.job_max_attempts")
            stale_before = now - timedelta(seconds=timeout)
            repo = self.jobs(session)
            for expired in await repo.expire(now, stale_before, max_attempts, LOCK_EXPIRED):
                logger.warning(
                    "job failed id=%s kind=%s attempts=%s: %s",
                    expired.id,
                    expired.kind,
                    expired.attempts,
                    LOCK_EXPIRED,
                )
            claimed = await repo.claim(self.worker_id, now, stale_before, 1)
        for job in claimed:
            await self.process(job)
        return len(claimed)

    def ensure_due(self, now: datetime) -> bool:
        if self.ensured_at is None:
            return True
        return (now - self.ensured_at).total_seconds() >= self.ensure_seconds

    # AI-CONTEXT: worker tuning comes from the fallback shop if one exists, else registry defaults.
    async def tuning(self, session: Any, key: str) -> Any:
        if self.store_id is None:
            return REGISTRY[key].default
        return await self.settings(session).get(key, self.store_id)

    async def paused(self, job: Job) -> bool:
        if job.kind not in PERIODIC_KINDS or self.store_active is None:
            return False
        async with self.unit_of_work() as session:
            return not await self.store_active(session, job.store_id)

    async def refresh_lock(self, job: Job) -> None:
        while True:
            await asyncio.sleep(self.lock_refresh_seconds or self.poll_seconds)
            try:
                async with self.unit_of_work() as session:
                    await self.jobs(session).touch(job.id, self.worker_id, self.clock.now())
            except Exception as failure:
                logger.warning("job lock refresh failed id=%s: %s", job.id, self.describe(failure))

    # AI-CONTEXT: jobs run at least once; handlers must be idempotent (claim/run/finish: 3 txns).
    async def process(self, job: Job) -> None:
        handler = self.handlers.get(job.kind)
        context = JobContext(
            job.id, job.store_id, job.attempts, self.clock.now(), self.unit_of_work
        )
        error: str | None = None
        refreshing = asyncio.create_task(self.refresh_lock(job))
        try:
            if handler is None:
                raise UnknownJobKind(fields={"kind": "unknown"})
            if await self.paused(job):
                logger.info("job skipped id=%s kind=%s: shop inactive", job.id, job.kind)
            else:
                await handler(job.payload, context)
        except Exception as failure:
            error = self.describe(failure)
        finally:
            refreshing.cancel()
            with suppress(asyncio.CancelledError):
                await refreshing
        async with self.unit_of_work() as session:
            await self.finish(session, job, error)

    async def finish(self, session: Any, job: Job, error: str | None) -> None:
        repo = self.jobs(session)
        now = self.clock.now()
        if error is None:
            await repo.complete(job.id, self.worker_id, now)
            logger.info("job done id=%s kind=%s attempt=%s", job.id, job.kind, job.attempts)
            return
        settings = self.settings(session)
        max_attempts = await settings.get("system.job_max_attempts", job.store_id)
        if job.attempts >= max_attempts:
            await repo.give_up(job.id, self.worker_id, now, error)
            logger.warning("job failed id=%s kind=%s attempts=%s", job.id, job.kind, job.attempts)
            return
        base = await settings.get("system.job_retry_base_seconds", job.store_id)
        cap = await settings.get("system.job_retry_max_seconds", job.store_id)
        delay = backoff_seconds(job.attempts, base, cap)
        await repo.retry(job.id, self.worker_id, now, error, now + timedelta(seconds=delay))
        logger.info("job retry id=%s kind=%s in=%ss", job.id, job.kind, delay)

    async def beat(self) -> None:
        async with self.unit_of_work() as session:
            repo = self.heartbeats(session)
            now = self.clock.now()
            if not self.pruned:
                await repo.prune(now - HEARTBEAT_RETENTION)
            await repo.beat(WorkerHeartbeat(self.worker_id, now, self.poll_seconds, self.version))
        self.pruned = True

    async def pause(self, seconds: float) -> None:
        with suppress(TimeoutError):
            await asyncio.wait_for(self.stopping.wait(), seconds)

    async def heartbeat_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                await self.beat()
                logger.debug("worker heartbeat id=%s", self.worker_id)
            except Exception as failure:
                logger.warning("worker heartbeat failed: %s", self.describe(failure))
            await self.pause(self.poll_seconds)

    async def run_forever(self) -> None:
        beating = asyncio.create_task(self.heartbeat_loop())
        await asyncio.sleep(0)
        try:
            while not self.stopping.is_set():
                try:
                    handled = await self.run_once()
                except Exception as failure:
                    logger.warning(
                        "worker waiting (database or migrations not ready?): %s; retry in %ss",
                        self.describe(failure),
                        self.error_pause_seconds,
                    )
                    await self.pause(self.error_pause_seconds)
                    continue
                if handled == 0:
                    await self.pause(self.poll_seconds)
        finally:
            beating.cancel()
            with suppress(asyncio.CancelledError):
                await beating
        logger.info("worker stopped id=%s", self.worker_id)
