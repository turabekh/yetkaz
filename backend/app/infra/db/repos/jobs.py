from datetime import datetime

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.jobs.entities import Job, JobStatus, WorkerHeartbeat
from app.infra.db.models import JobRow, WorkerHeartbeatRow

PENDING = "status = 'queued' AND dedupe_key IS NOT NULL"


def job_from_row(row: JobRow) -> Job:
    return Job(
        id=row.id,
        store_id=row.store_id,
        kind=row.kind,
        payload=dict(row.payload or {}),
        status=JobStatus(row.status),
        attempts=row.attempts,
        run_at=row.run_at,
        created_at=row.created_at,
        locked_by=row.locked_by,
        locked_at=row.locked_at,
        last_error=row.last_error,
        dedupe_key=row.dedupe_key,
    )


class SqlJobRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, job: Job) -> None:
        self.session.add(
            JobRow(
                id=job.id,
                store_id=job.store_id,
                kind=job.kind,
                payload=job.payload,
                status=job.status.value,
                attempts=job.attempts,
                run_at=job.run_at,
                created_at=job.created_at,
                updated_at=job.created_at,
                dedupe_key=job.dedupe_key,
            )
        )
        await self.session.flush()

    async def add_once(self, job: Job) -> bool:
        statement = (
            insert(JobRow)
            .values(
                id=job.id,
                store_id=job.store_id,
                kind=job.kind,
                payload=job.payload,
                status=job.status.value,
                attempts=job.attempts,
                run_at=job.run_at,
                created_at=job.created_at,
                updated_at=job.created_at,
                dedupe_key=job.dedupe_key,
            )
            .on_conflict_do_nothing(
                index_elements=[JobRow.store_id, JobRow.dedupe_key],
                index_where=text(PENDING),
            )
            .returning(JobRow.id)
        )
        return (await self.session.scalar(statement)) is not None

    async def claim(
        self, worker_id: str, now: datetime, stale_before: datetime, limit: int
    ) -> list[Job]:
        ready = (
            select(JobRow.id)
            .where(
                or_(
                    and_(JobRow.status == JobStatus.QUEUED.value, JobRow.run_at <= now),
                    and_(JobRow.status == JobStatus.RUNNING.value, JobRow.locked_at < stale_before),
                )
            )
            .order_by(JobRow.run_at, JobRow.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        statement = (
            update(JobRow)
            .where(JobRow.id.in_(ready))
            .values(
                status=JobStatus.RUNNING.value,
                attempts=JobRow.attempts + 1,
                locked_by=worker_id,
                locked_at=now,
                updated_at=now,
            )
            .returning(JobRow)
            .execution_options(synchronize_session=False)
        )
        rows = (await self.session.scalars(statement)).all()
        return sorted((job_from_row(r) for r in rows), key=lambda j: (j.run_at, j.id))

    async def expire(
        self, now: datetime, stale_before: datetime, max_attempts: int, error: str
    ) -> list[Job]:
        statement = (
            update(JobRow)
            .where(
                JobRow.status == JobStatus.RUNNING.value,
                JobRow.locked_at < stale_before,
                JobRow.attempts >= max_attempts,
            )
            .values(
                status=JobStatus.FAILED.value,
                last_error=error,
                locked_by=None,
                locked_at=None,
                updated_at=now,
            )
            .returning(JobRow)
            .execution_options(synchronize_session=False)
        )
        return [job_from_row(r) for r in (await self.session.scalars(statement)).all()]

    async def touch(self, job_id: str, worker_id: str, now: datetime) -> None:
        await self.session.execute(
            update(JobRow)
            .where(
                JobRow.id == job_id,
                JobRow.locked_by == worker_id,
                JobRow.status == JobStatus.RUNNING.value,
            )
            .values(locked_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )

    async def release(self, job_id: str, worker_id: str, now: datetime, **values: object) -> None:
        await self.session.execute(
            update(JobRow)
            .where(JobRow.id == job_id, JobRow.locked_by == worker_id)
            .values(locked_by=None, locked_at=None, updated_at=now, **values)
            .execution_options(synchronize_session=False)
        )

    async def complete(self, job_id: str, worker_id: str, now: datetime) -> None:
        await self.release(job_id, worker_id, now, status=JobStatus.DONE.value)

    # AI-CONTEXT: a retried job drops its dedupe_key so it cannot collide with the queued next run.
    async def retry(
        self, job_id: str, worker_id: str, now: datetime, error: str, run_at: datetime
    ) -> None:
        await self.release(
            job_id,
            worker_id,
            now,
            status=JobStatus.QUEUED.value,
            last_error=error,
            run_at=run_at,
            dedupe_key=None,
        )

    async def give_up(self, job_id: str, worker_id: str, now: datetime, error: str) -> None:
        await self.release(job_id, worker_id, now, status=JobStatus.FAILED.value, last_error=error)

    async def get(self, job_id: str) -> Job | None:
        row = await self.session.get(JobRow, job_id, populate_existing=True)
        return job_from_row(row) if row else None

    async def depth(self, store_id: str | None = None) -> int:
        return await self.count((JobStatus.QUEUED.value, JobStatus.RUNNING.value), store_id)

    async def failed(self, store_id: str | None = None) -> int:
        return await self.count((JobStatus.FAILED.value,), store_id)

    async def count(self, statuses: tuple[str, ...], store_id: str | None) -> int:
        statement = select(func.count()).select_from(JobRow).where(JobRow.status.in_(statuses))
        if store_id is not None:
            statement = statement.where(JobRow.store_id == store_id)
        return int(await self.session.scalar(statement) or 0)


class SqlHeartbeatRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def beat(self, heartbeat: WorkerHeartbeat) -> None:
        statement = insert(WorkerHeartbeatRow).values(
            worker_id=heartbeat.worker_id,
            last_seen=heartbeat.last_seen,
            poll_seconds=heartbeat.poll_seconds,
            version=heartbeat.version,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[WorkerHeartbeatRow.worker_id],
            set_={
                "last_seen": statement.excluded.last_seen,
                "poll_seconds": statement.excluded.poll_seconds,
                "version": statement.excluded.version,
            },
        )
        await self.session.execute(statement)

    async def prune(self, before: datetime) -> None:
        await self.session.execute(
            delete(WorkerHeartbeatRow).where(WorkerHeartbeatRow.last_seen < before)
        )

    async def latest(self) -> WorkerHeartbeat | None:
        row = await self.session.scalar(
            select(WorkerHeartbeatRow).order_by(WorkerHeartbeatRow.last_seen.desc()).limit(1)
        )
        if row is None:
            return None
        return WorkerHeartbeat(row.worker_id, row.last_seen, row.poll_seconds, row.version)
