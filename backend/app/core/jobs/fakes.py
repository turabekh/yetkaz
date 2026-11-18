from dataclasses import replace
from datetime import datetime

from app.core.jobs.entities import Job, JobStatus, WorkerHeartbeat


class InMemoryJobRepo:
    def __init__(self) -> None:
        self.rows: dict[str, Job] = {}

    async def add(self, job: Job) -> None:
        self.rows[job.id] = job

    async def add_once(self, job: Job) -> bool:
        pending = (JobStatus.QUEUED,)
        for row in self.rows.values():
            same = row.store_id == job.store_id and row.dedupe_key == job.dedupe_key
            if same and row.status in pending:
                return False
        self.rows[job.id] = job
        return True

    async def claim(
        self, worker_id: str, now: datetime, stale_before: datetime, limit: int
    ) -> list[Job]:
        ready = [
            j
            for j in self.rows.values()
            if (j.status is JobStatus.QUEUED and j.run_at <= now)
            or (j.status is JobStatus.RUNNING and j.locked_at and j.locked_at < stale_before)
        ]
        ready.sort(key=lambda j: (j.run_at, j.id))
        claimed = []
        for job in ready[:limit]:
            taken = replace(
                job,
                status=JobStatus.RUNNING,
                attempts=job.attempts + 1,
                locked_by=worker_id,
                locked_at=now,
            )
            self.rows[job.id] = taken
            claimed.append(taken)
        return claimed

    async def expire(
        self, now: datetime, stale_before: datetime, max_attempts: int, error: str
    ) -> list[Job]:
        expired = []
        for job in list(self.rows.values()):
            stale = job.locked_at is not None and job.locked_at < stale_before
            if job.status is JobStatus.RUNNING and stale and job.attempts >= max_attempts:
                failed = replace(
                    job, status=JobStatus.FAILED, last_error=error, locked_by=None, locked_at=None
                )
                self.rows[job.id] = failed
                expired.append(failed)
        return expired

    async def touch(self, job_id: str, worker_id: str, now: datetime) -> None:
        job = self.owned(job_id, worker_id)
        if job and job.status is JobStatus.RUNNING:
            self.rows[job_id] = replace(job, locked_at=now)

    def owned(self, job_id: str, worker_id: str) -> Job | None:
        job = self.rows.get(job_id)
        return job if job and job.locked_by == worker_id else None

    async def complete(self, job_id: str, worker_id: str, now: datetime) -> None:
        if job := self.owned(job_id, worker_id):
            self.rows[job_id] = replace(job, status=JobStatus.DONE, locked_by=None, locked_at=None)

    async def retry(
        self, job_id: str, worker_id: str, now: datetime, error: str, run_at: datetime
    ) -> None:
        if job := self.owned(job_id, worker_id):
            self.rows[job_id] = replace(
                job,
                status=JobStatus.QUEUED,
                run_at=run_at,
                last_error=error,
                locked_by=None,
                locked_at=None,
                dedupe_key=None,
            )

    async def give_up(self, job_id: str, worker_id: str, now: datetime, error: str) -> None:
        if job := self.owned(job_id, worker_id):
            self.rows[job_id] = replace(
                job, status=JobStatus.FAILED, last_error=error, locked_by=None, locked_at=None
            )

    async def get(self, job_id: str) -> Job | None:
        return self.rows.get(job_id)

    async def depth(self) -> int:
        return sum(
            1 for j in self.rows.values() if j.status in (JobStatus.QUEUED, JobStatus.RUNNING)
        )


class InMemoryHeartbeatRepo:
    def __init__(self) -> None:
        self.rows: dict[str, WorkerHeartbeat] = {}

    async def beat(self, heartbeat: WorkerHeartbeat) -> None:
        self.rows[heartbeat.worker_id] = heartbeat

    async def prune(self, before: datetime) -> None:
        self.rows = {k: h for k, h in self.rows.items() if h.last_seen >= before}

    async def latest(self) -> WorkerHeartbeat | None:
        return max(self.rows.values(), key=lambda h: h.last_seen, default=None)
