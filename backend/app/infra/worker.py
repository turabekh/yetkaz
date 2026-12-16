import os
import secrets
import socket
from collections.abc import Callable
from typing import Any

from app.core.accounts.service import DEFAULT_STORE_SLUG
from app.core.clock import Clock, SystemClock
from app.core.delivery.dispatch import AUTO_ENABLED, kick_sweep
from app.core.jobs.registry import (
    COURIER_CARD,
    DAILY_ALERTS,
    DISPATCH_AUTO,
    DISPATCH_SWEEP,
    HANDLERS,
    ORDER_CHAT_ALERT,
    ORDER_NOTIFY,
    ORDER_STAFF_ALERT,
    PRUNE_GUEST_CARTS,
    SUBSTITUTION_EXPIRE,
    SUBSTITUTION_NOTIFY,
    VOICE_OPERATOR_ALERT,
    VOICE_OPERATOR_DISMISSED,
    VOICE_OPERATOR_REPLY,
    VOICE_PROCESS,
    VOICE_PROPOSAL_EXPIRE,
    VOICE_PROPOSAL_SEND,
    VOICE_RETENTION,
    VOICE_STUCK_SWEEP,
    YANDEX_BOOK,
    YANDEX_CANCEL,
    YANDEX_POLL,
    YANDEX_TRACKING,
    Handler,
)
from app.core.jobs.service import JobsService, Worker, secret_values
from app.core.messaging.ports import Messenger
from app.core.storage.ports import FileStorage
from app.core.voice.matching import LlmProductPicker
from app.core.voice.parsing import LlmOrderParser
from app.core.voice.stt import SpeechToText
from app.infra.accounts import settings_service_factory, shop_token_reader
from app.infra.catalog import build_file_storage
from app.infra.db.engine import build_engine, build_session_factory, unit_of_work_factory
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo
from app.infra.environment import ProcessEnvironment
from app.infra.messaging import FixedMessengers, MessengerPool, as_pool
from app.infra.order_chat import order_chat_alert_job
from app.infra.orders import (
    cart_prune_handler,
    cart_prune_scheduler_factory,
    order_notify_job,
    order_staff_alert_job,
)
from app.infra.stock_alerts import alert_handler, alert_scheduler_factory
from app.infra.voice import voice_process_job
from app.infra.voice_retention import voice_retention_job, voice_retention_scheduler_factory
from app.infra.voice_stuck import stuck_sweep_job, stuck_sweep_scheduler_factory
from app.settings import get_settings
from app.version import app_version


async def main_store(session: Any) -> str | None:
    store = await SqlStoreRepo(session).get_by_slug(DEFAULT_STORE_SLUG)
    return store.id if store else None


def process_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(3)}"


def default_file_storage() -> FileStorage:
    settings = get_settings()
    return build_file_storage(settings.file_storage, settings.files_dir)


def per_shop(
    messengers: MessengerPool | FixedMessengers, build: Callable[[Messenger], Handler]
) -> Handler:
    if isinstance(messengers, FixedMessengers):
        return build(messengers.messenger)

    async def handle(payload: dict[str, Any], context: Any) -> None:
        await build(await messengers.for_store(context.store_id))(payload, context)

    return handle


def worker_handlers(
    clock: Clock,
    messenger: Messenger | MessengerPool | FixedMessengers,
    storage: FileStorage | None = None,
    stt: SpeechToText | None = None,
    llm: LlmOrderParser | None = None,
    picker: LlmProductPicker | None = None,
) -> dict[str, Handler]:
    # AI-CONTEXT: imported here because app.infra.addresses imports this module (cycle).
    from app.infra.couriers import (
        courier_card_job,
        dispatch_auto_job,
        dispatch_sweep_job,
        yandex_book_job,
        yandex_cancel_job,
        yandex_poll_job,
        yandex_tracking_job,
    )
    from app.infra.picking import substitution_expire_job, substitution_notify_job
    from app.infra.voice_proposals import (
        operator_alert_job,
        operator_dismissed_job,
        operator_reply_job,
        proposal_expire_job,
        proposal_send_job,
    )

    files = storage or default_file_storage()
    pool = as_pool(messenger)
    return {
        **HANDLERS,
        DAILY_ALERTS: per_shop(pool, lambda m: alert_handler(clock, m)),
        PRUNE_GUEST_CARTS: cart_prune_handler(clock),
        ORDER_NOTIFY: per_shop(pool, lambda m: order_notify_job(clock, m)),
        ORDER_STAFF_ALERT: per_shop(pool, lambda m: order_staff_alert_job(clock, m)),
        ORDER_CHAT_ALERT: per_shop(pool, lambda m: order_chat_alert_job(clock, m)),
        SUBSTITUTION_EXPIRE: substitution_expire_job(clock),
        SUBSTITUTION_NOTIFY: per_shop(pool, lambda m: substitution_notify_job(clock, m)),
        COURIER_CARD: per_shop(pool, lambda m: courier_card_job(clock, m)),
        YANDEX_TRACKING: per_shop(pool, lambda m: yandex_tracking_job(clock, m)),
        YANDEX_BOOK: yandex_book_job(clock),
        YANDEX_POLL: yandex_poll_job(clock),
        YANDEX_CANCEL: yandex_cancel_job(clock),
        DISPATCH_AUTO: dispatch_auto_job(clock),
        DISPATCH_SWEEP: dispatch_sweep_job(clock),
        VOICE_PROCESS: per_shop(
            pool, lambda m: voice_process_job(clock, m, files, stt, llm, picker)
        ),
        VOICE_RETENTION: voice_retention_job(clock, files),
        VOICE_STUCK_SWEEP: per_shop(pool, lambda m: stuck_sweep_job(clock, m, files)),
        VOICE_PROPOSAL_SEND: per_shop(pool, lambda m: proposal_send_job(clock, m)),
        VOICE_PROPOSAL_EXPIRE: proposal_expire_job(clock),
        VOICE_OPERATOR_ALERT: per_shop(pool, lambda m: operator_alert_job(clock, m)),
        VOICE_OPERATOR_DISMISSED: per_shop(pool, lambda m: operator_dismissed_job(clock, m)),
        VOICE_OPERATOR_REPLY: per_shop(pool, lambda m: operator_reply_job(clock, m)),
    }


def schedule_on_start(clock: Clock) -> Any:
    scheduler = alert_scheduler_factory(clock)
    cart_scheduler = cart_prune_scheduler_factory(clock)
    voice_scheduler = voice_retention_scheduler_factory(clock)
    stuck_scheduler = stuck_sweep_scheduler_factory(clock)
    from app.infra.couriers import yandex_poll_scheduler_factory

    yandex_scheduler = yandex_poll_scheduler_factory(clock)
    settings = settings_service_factory(clock)

    async def on_start(session: Any, store_id: str) -> None:
        await scheduler(session).ensure_daily(store_id)
        await cart_scheduler(session).ensure_daily(store_id)
        await voice_scheduler(session).ensure_daily(store_id)
        await stuck_scheduler(session).ensure_next(store_id)
        await yandex_scheduler(session).ensure_next(store_id)
        if await settings(session).get(AUTO_ENABLED, store_id):
            await kick_sweep(JobsService(SqlJobRepo(session), clock), store_id)

    return on_start


def ensure_periodic_jobs(clock: Clock) -> Any:
    ensure_shop = schedule_on_start(clock)

    async def ensure(session: Any) -> None:
        for store_id in await SqlStoreRepo(session).active_ids():
            await ensure_shop(session, store_id)

    return ensure


async def store_is_active(session: Any, store_id: str) -> bool:
    return await SqlStoreRepo(session).is_active(store_id)


def build_worker(
    database_url: str,
    worker_id: str | None = None,
    clock: Clock | None = None,
    messenger: Messenger | MessengerPool | None = None,
) -> tuple[Worker, Any]:
    engine = build_engine(database_url)
    clock = clock or SystemClock()
    unit_of_work = unit_of_work_factory(build_session_factory(engine))
    messengers = messenger or MessengerPool(shop_token_reader(unit_of_work, clock))
    worker = Worker(
        worker_id=worker_id or process_worker_id(),
        version=app_version(),
        clock=clock,
        unit_of_work=unit_of_work,
        jobs=SqlJobRepo,
        heartbeats=SqlHeartbeatRepo,
        settings=settings_service_factory(clock),
        resolve_store=main_store,
        handlers=worker_handlers(clock, messengers),
        secrets=secret_values(ProcessEnvironment()),
        ensure_periodic=ensure_periodic_jobs(clock),
        store_active=store_is_active,
    )
    return worker, engine
