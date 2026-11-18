from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class Job:
    id: str
    store_id: str
    kind: str
    payload: dict[str, Any]
    status: JobStatus
    attempts: int
    run_at: datetime
    created_at: datetime
    locked_by: str | None = None
    locked_at: datetime | None = None
    last_error: str | None = None
    dedupe_key: str | None = None


@dataclass(frozen=True)
class JobContext:
    job_id: str
    store_id: str
    attempt: int
    now: datetime
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = field(
        default=None, repr=False
    )


@dataclass(frozen=True)
class WorkerHeartbeat:
    worker_id: str
    last_seen: datetime
    poll_seconds: int
    version: str
