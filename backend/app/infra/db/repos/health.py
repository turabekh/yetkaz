import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.dev.entities import DatabaseHealth
from app.core.jobs.entities import WorkerHeartbeat
from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo


class SqlHealthProbe:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def database(self) -> DatabaseHealth:
        started = time.perf_counter()
        try:
            await self.session.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError) as error:
            return DatabaseHealth(False, None, type(error).__name__)
        return DatabaseHealth(True, round((time.perf_counter() - started) * 1000, 2))

    async def queue_depth(self) -> int | None:
        try:
            async with self.session.begin_nested():
                return await SqlJobRepo(self.session).depth()
        except (SQLAlchemyError, OSError):
            return None

    async def worker(self) -> WorkerHeartbeat | None:
        try:
            async with self.session.begin_nested():
                return await SqlHeartbeatRepo(self.session).latest()
        except (SQLAlchemyError, OSError):
            return None
