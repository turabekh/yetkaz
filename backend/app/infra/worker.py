import os
import secrets
import socket
from typing import Any

from app.core.accounts.service import DEFAULT_STORE_SLUG
from app.core.clock import SystemClock
from app.core.jobs.service import Worker, secret_values
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_engine, build_session_factory, unit_of_work_factory
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo
from app.infra.environment import ProcessEnvironment
from app.version import app_version


async def main_store(session: Any) -> str | None:
    store = await SqlStoreRepo(session).get_by_slug(DEFAULT_STORE_SLUG)
    return store.id if store else None


def process_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(3)}"


def build_worker(database_url: str, worker_id: str | None = None) -> tuple[Worker, Any]:
    engine = build_engine(database_url)
    clock = SystemClock()
    worker = Worker(
        worker_id=worker_id or process_worker_id(),
        version=app_version(),
        clock=clock,
        unit_of_work=unit_of_work_factory(build_session_factory(engine)),
        jobs=SqlJobRepo,
        heartbeats=SqlHeartbeatRepo,
        settings=settings_service_factory(clock),
        resolve_store=main_store,
        secrets=secret_values(ProcessEnvironment()),
    )
    return worker, engine
