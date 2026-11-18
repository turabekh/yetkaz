import asyncio
import logging
import os
import socket
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest

from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.dev.entities import DatabaseHealth
from app.core.dev.service import DevService
from app.core.jobs.entities import JobStatus, WorkerHeartbeat
from app.core.jobs.errors import UnknownJobKind
from app.core.jobs.fakes import InMemoryHeartbeatRepo, InMemoryJobRepo
from app.core.jobs.service import (
    MAX_ERROR_LENGTH,
    JobsService,
    Worker,
    backoff_seconds,
    describe,
    secret_values,
    worker_status,
)
from app.core.settings.entities import ConfigValue
from app.core.settings.fakes import FakeEnvironment, InMemoryConfigRepo
from app.core.settings.registry import REGISTRY
from app.core.settings.service import SettingsService
from app.infra.worker import process_worker_id

STORE = "store-1"


class Harness:
    def __init__(self, handlers=None, overrides=None) -> None:
        self.clock = FixedClock()
        self.repo = InMemoryJobRepo()
        self.beats = InMemoryHeartbeatRepo()
        self.config = InMemoryConfigRepo()
        for key, value in (overrides or {}).items():
            self.config.rows[(STORE, key)] = ConfigValue(STORE, key, value, None, self.clock.now())
        self.calls: list[dict] = []
        self.handlers = handlers or {"system.noop": self.record}
        self.jobs = JobsService(self.repo, self.clock, self.handlers)

        @asynccontextmanager
        async def unit_of_work():
            yield None

        async def resolve(session):
            return STORE

        self.worker = Worker(
            worker_id="w1",
            version="test",
            clock=self.clock,
            unit_of_work=unit_of_work,
            jobs=lambda s: self.repo,
            heartbeats=lambda s: self.beats,
            settings=lambda s: SettingsService(
                self.config,
                FakeEnvironment(),
                self.clock,
                AuditService(InMemoryAuditRepo(), self.clock, AuditContext()),
            ),
            resolve_store=resolve,
            handlers=self.handlers,
        )

    async def record(self, payload, context):
        self.calls.append({"payload": payload, "attempt": context.attempt})


async def failing(payload, context):
    raise RuntimeError("courier api down")


async def test_a_successful_job_runs_its_handler_once_and_is_marked_done():
    h = Harness()
    job = await h.jobs.enqueue("system.noop", {"n": 1}, STORE)
    assert await h.worker.run_once() == 1
    stored = await h.repo.get(job.id)
    assert stored.status is JobStatus.DONE
    assert (stored.attempts, stored.locked_by, stored.last_error) == (1, None, None)
    assert h.calls == [{"payload": {"n": 1}, "attempt": 1}]
    assert await h.worker.run_once() == 0


async def test_a_failing_job_is_retried_with_exponential_backoff_and_keeps_the_last_error():
    h = Harness(handlers={"system.noop": failing})
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    start = h.clock.now()
    await h.worker.run_once()
    first = await h.repo.get(job.id)
    assert first.status is JobStatus.QUEUED
    assert first.attempts == 1
    assert first.run_at == start + timedelta(seconds=10)
    assert first.last_error == "RuntimeError: courier api down"
    assert await h.worker.run_once() == 0
    h.clock.advance(timedelta(seconds=10))
    await h.worker.run_once()
    second = await h.repo.get(job.id)
    assert second.attempts == 2
    assert second.run_at == h.clock.now() + timedelta(seconds=20)


async def test_a_job_that_keeps_failing_gives_up_after_the_max_attempts_setting():
    h = Harness(handlers={"system.noop": failing}, overrides={"system.job_max_attempts": 3})
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    for _ in range(3):
        await h.worker.run_once()
        h.clock.advance(timedelta(hours=2))
    gave_up = await h.repo.get(job.id)
    assert gave_up.status is JobStatus.FAILED
    assert gave_up.attempts == 3
    assert gave_up.last_error == "RuntimeError: courier api down"
    assert await h.worker.run_once() == 0


@pytest.mark.parametrize(
    ("attempt", "expected"), [(1, 10), (2, 20), (3, 40), (9, 2560), (10, 3600), (30, 3600)]
)
def test_backoff_doubles_from_the_base_and_stops_at_the_cap(attempt, expected):
    assert backoff_seconds(attempt, 10, 3600) == expected


async def test_retry_delay_reads_base_and_cap_from_settings():
    h = Harness(
        handlers={"system.noop": failing},
        overrides={"system.job_retry_base_seconds": 7, "system.job_retry_max_seconds": 9},
    )
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    await h.worker.run_once()
    assert (await h.repo.get(job.id)).run_at == h.clock.now() + timedelta(seconds=7)
    h.clock.advance(timedelta(seconds=7))
    await h.worker.run_once()
    assert (await h.repo.get(job.id)).run_at == h.clock.now() + timedelta(seconds=9)


async def test_a_job_scheduled_for_later_is_not_claimed_before_its_time():
    h = Harness()
    job = await h.jobs.enqueue("system.noop", {}, STORE, run_at=h.clock.now() + timedelta(hours=1))
    assert await h.worker.run_once() == 0
    h.clock.advance(timedelta(hours=1))
    assert await h.worker.run_once() == 1
    assert (await h.repo.get(job.id)).status is JobStatus.DONE


async def test_enqueueing_an_unknown_kind_is_refused_with_jobs_unknown_kind():
    h = Harness()
    with pytest.raises(UnknownJobKind) as raised:
        await h.jobs.enqueue("system.nope", {}, STORE)
    assert raised.value.code == "jobs.unknown_kind"
    assert h.repo.rows == {}


async def test_a_claimed_job_whose_kind_has_no_handler_fails_with_unknown_kind():
    h = Harness()
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    h.handlers.clear()
    await h.worker.run_once()
    assert (await h.repo.get(job.id)).last_error.startswith("UnknownJobKind: jobs.unknown_kind")


def test_last_error_is_the_exception_class_and_message_truncated():
    text = describe(ValueError("x" * 5000))
    assert text.startswith("ValueError: xxx")
    assert len(text) == MAX_ERROR_LENGTH


async def test_a_running_job_with_a_lock_older_than_the_timeout_is_reclaimed():
    h = Harness()
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    await h.repo.claim("dead-worker", h.clock.now(), h.clock.now() - timedelta(seconds=600), 1)
    assert await h.worker.run_once() == 0
    h.clock.advance(timedelta(seconds=601))
    assert await h.worker.run_once() == 1
    stored = await h.repo.get(job.id)
    assert (stored.status, stored.attempts) == (JobStatus.DONE, 2)


async def test_heartbeat_records_worker_id_poll_interval_and_version():
    h = Harness(overrides={"system.worker_poll_seconds": 4})
    await h.worker.run_once()
    await h.worker.beat()
    beat = await h.beats.latest()
    assert (beat.worker_id, beat.poll_seconds, beat.version) == ("w1", 4, "test")


async def test_stop_ends_run_forever_after_the_current_loop():
    h = Harness()
    await h.jobs.enqueue("system.noop", {}, STORE)

    async def stop_after(payload, context):
        h.worker.stop()

    h.handlers["system.noop"] = stop_after
    await h.worker.run_forever()
    assert await h.repo.depth() == 0
    assert "w1" in h.beats.rows


def test_worker_status_is_ok_when_recent_stale_when_silent_and_absent_without_heartbeat():
    clock = FixedClock()
    now = clock.now()
    assert worker_status(None, now) == "absent"
    recent = WorkerHeartbeat("w1", now - timedelta(seconds=5), 2, "v")
    silent = WorkerHeartbeat("w1", now - timedelta(seconds=60), 2, "v")
    assert worker_status(recent, now) == "ok"
    assert worker_status(silent, now) == "stale"


class BeatingProbe:
    def __init__(self, heartbeat) -> None:
        self.heartbeat = heartbeat

    async def database(self):
        return DatabaseHealth(True, 1.0)

    async def queue_depth(self):
        return 3

    async def worker(self):
        return self.heartbeat


async def test_dev_health_reports_worker_status_last_seen_and_queue_depth(tmp_path):
    clock = FixedClock()
    seen = clock.now() - timedelta(seconds=1)
    service = DevService(files=None, clock=clock, environment=FakeEnvironment())
    health = await service.health(BeatingProbe(WorkerHeartbeat("w1", seen, 2, "v")), "dev")
    assert (health.worker_status, health.worker_last_seen, health.queue_depth) == ("ok", seen, 3)


def test_worker_settings_are_registered_in_the_system_group_with_english_labels():
    keys = (
        "system.job_max_attempts",
        "system.job_retry_base_seconds",
        "system.job_retry_max_seconds",
        "system.worker_poll_seconds",
        "system.job_lock_timeout_seconds",
    )
    for key in keys:
        definition = REGISTRY[key]
        assert definition.group == "system"
        assert definition.label
        assert definition.description
        assert definition.min <= definition.default <= definition.max


async def test_a_stale_job_that_used_all_attempts_is_failed_with_lock_expired_not_rerun():
    h = Harness(overrides={"system.job_max_attempts": 2})
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    stale_before = h.clock.now() - timedelta(seconds=600)
    await h.repo.claim("dead-worker", h.clock.now(), stale_before, 1)
    h.clock.advance(timedelta(seconds=601))
    await h.repo.claim("dead-worker", h.clock.now(), h.clock.now() - timedelta(seconds=600), 1)
    h.clock.advance(timedelta(seconds=601))
    assert await h.worker.run_once() == 0
    stored = await h.repo.get(job.id)
    assert (stored.status, stored.attempts, stored.last_error) == (
        JobStatus.FAILED,
        2,
        "lock expired",
    )
    assert stored.locked_by is None
    assert h.calls == []


async def test_a_running_job_whose_lock_is_refreshed_is_not_reclaimed_by_another_worker():
    h = Harness()
    release = asyncio.Event()
    started = asyncio.Event()

    async def long_job(payload, context):
        started.set()
        await release.wait()

    touched = asyncio.Event()
    start = h.clock.now()
    real_touch = h.repo.touch

    async def touch(job_id, worker_id, now):
        await real_touch(job_id, worker_id, now)
        if now > start and worker_id == "w1":
            touched.set()

    h.repo.touch = touch
    h.handlers["system.noop"] = long_job
    h.worker.lock_refresh_seconds = 0.01
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    running = asyncio.create_task(h.worker.run_once())
    await started.wait()
    h.clock.advance(timedelta(seconds=601))
    await touched.wait()
    assert (await h.repo.get(job.id)).locked_at == h.clock.now()
    other = Harness()
    other.repo = h.repo
    other.worker.jobs = lambda s: h.repo
    assert await other.worker.run_once() == 0
    assert (await h.repo.get(job.id)).locked_by == "w1"
    release.set()
    assert await running == 1
    stored = await h.repo.get(job.id)
    assert (stored.status, stored.attempts) == (JobStatus.DONE, 1)


def test_last_error_masks_registered_secrets_present_in_the_environment():
    token = "123456:telegram-bot-token-value"
    environment = FakeEnvironment({"TELEGRAM_BOT_TOKEN": token, "CLICK_SECRET_KEY": "short"})
    secrets = secret_values(environment)
    error = RuntimeError(f"POST https://api.telegram.org/bot{token}/send failed; key short")
    assert describe(error, secrets) == (
        "RuntimeError: POST https://api.telegram.org/bot***/send failed; key short"
    )


async def test_the_worker_masks_secrets_in_the_stored_last_error():
    token = "sk-live-0123456789"

    async def leaky(payload, context):
        raise RuntimeError(f"auth failed for {token}")

    h = Harness(handlers={"system.noop": leaky})
    h.worker.secrets = (token,)
    job = await h.jobs.enqueue("system.noop", {}, STORE)
    await h.worker.run_once()
    assert (await h.repo.get(job.id)).last_error == "RuntimeError: auth failed for ***"


async def test_first_heartbeat_prunes_heartbeats_older_than_a_day():
    h = Harness()
    old = WorkerHeartbeat("gone", h.clock.now() - timedelta(days=1, seconds=1), 2, "v")
    recent = WorkerHeartbeat("alive", h.clock.now() - timedelta(hours=23), 2, "v")
    h.beats.rows = {"gone": old, "alive": recent}
    await h.worker.beat()
    assert set(h.beats.rows) == {"alive", "w1"}


async def test_heartbeat_is_logged_at_debug_so_the_worker_log_stays_quiet(caplog):
    h = Harness()
    caplog.set_level(logging.INFO, logger="app.worker")

    async def stop_soon():
        await asyncio.sleep(0.05)
        h.worker.stop()

    await asyncio.gather(h.worker.run_forever(), stop_soon())
    assert not [r for r in caplog.records if "heartbeat" in r.getMessage()]


def test_process_worker_id_has_host_pid_and_a_random_suffix_per_start():
    first, second = process_worker_id(), process_worker_id()
    host, pid, suffix = first.split(":")
    assert (host, pid) == (socket.gethostname(), str(os.getpid()))
    assert len(suffix) == 6
    assert first != second
