import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError, TelegramServerError, TelegramUnauthorizedError

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.core.accounts.ports import LoginThrottle
from app.core.accounts.telegram_link import TelegramLinkService
from app.core.clock import Clock, SystemClock
from app.core.messaging.ports import Messenger
from app.core.telegram.service import CallbackService, TelegramChatService
from app.core.telegram.status import (
    STATE_OK,
    STATE_PENDING,
    TOKEN_KEY,
    BotStatus,
    TelegramStatusService,
)
from app.core.tenancy.links import default_host
from app.core.voice.intake import VoiceIntakeService
from app.infra.accounts import settings_service_factory, telegram_link_service_factory
from app.infra.addresses import address_draft_scope
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.couriers import courier_tap_scope
from app.infra.db.engine import build_engine, build_session_factory, unit_of_work_factory
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.telegram import (
    SqlBotStatusRepo,
    SqlCallbackRepo,
    SqlTelegramChatRepo,
    SqlTelegramUsers,
)
from app.infra.messaging import (
    TOKEN_MISSING,
    TOKEN_USABLE,
    raw_bot_token,
    token_state,
    usable_token,
)
from app.infra.picking import order_cancel_tap_scope, substitution_tap_scope
from app.infra.telegram.fleet import BotFleet, ShopTarget
from app.infra.telegram.messenger import TelegramMessenger
from app.infra.telegram.webhook import serve_webhook, webhook_path, webhook_secret
from app.infra.voice import voice_intake_factory
from app.infra.voice_proposals import proposal_tap_scope
from app.infra.worker import main_store
from app.settings import get_settings, usable_secret_key

log = logging.getLogger("app.bot")
IDLE_LINE = "bot idle: TELEGRAM_BOT_TOKEN not set"
MALFORMED_LINE = "bot idle: TELEGRAM_BOT_TOKEN set but malformed"
REJECTED_LINE = "bot idle: token rejected by Telegram"
WEBHOOK_URL_LINE = (
    "bot idle: TELEGRAM_WEBHOOK_URL must be an https URL with a path and no query; not polling"
)
WEBHOOK_SECRET_LINE = (
    "bot idle: webhook mode needs SECRET_KEY set to a random string of at least 32 bytes"
)
POLLING = "polling"
WEBHOOK = "webhook"
MAX_BACKOFF = 60.0
DEFAULT_WEBHOOK_PORT = 8043


def chat_scope(unit_of_work: Any, clock: Clock, store_id: str) -> Any:
    settings = settings_service_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[TelegramChatService]:
        async with unit_of_work() as session:
            service_settings = settings(session)

            async def webapp_url() -> str:
                return str(await service_settings.get("telegram.webapp_url", store_id) or "")

            yield TelegramChatService(
                SqlTelegramChatRepo(session),
                SqlTelegramUsers(session),
                CallbackService(SqlCallbackRepo(session), clock, store_id),
                clock,
                store_id,
                webapp_url,
            )

    return scope


def link_scope(
    unit_of_work: Any, clock: Clock, throttle: LoginThrottle, store_id: str | None = None
) -> Any:
    build = telegram_link_service_factory(clock, throttle)

    @asynccontextmanager
    async def scope() -> AsyncIterator[TelegramLinkService]:
        async with unit_of_work() as session:
            yield replace(build(session), store_id=store_id)

    return scope


def voice_intake_scope(unit_of_work: Any, clock: Clock, store_id: str) -> Any:
    build = voice_intake_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[VoiceIntakeService]:
        async with unit_of_work() as session:
            yield build(session, store_id)

    return scope


def bot_services(
    unit_of_work: Any,
    messenger: Messenger,
    clock: Clock | None = None,
    throttle: LoginThrottle | None = None,
    *,
    store_id: str,
) -> BotServices:
    clock = clock or SystemClock()
    return BotServices(
        chat_scope(unit_of_work, clock, store_id),
        messenger,
        link_scope(unit_of_work, clock, throttle or InMemoryLoginThrottle(), store_id),
        address_draft_scope(unit_of_work, clock, store_id),
        substitution_tap_scope(unit_of_work, clock, store_id),
        courier_tap_scope(unit_of_work, clock, store_id),
        order_cancel_tap_scope(unit_of_work, clock, store_id),
        voice_intake_scope(unit_of_work, clock, store_id),
        proposal_tap_scope(unit_of_work, clock, store_id),
    )


async def fallback_store_id(unit_of_work: Any) -> str:
    async with unit_of_work() as session:
        store_id = await main_store(session)
    if store_id is None:
        raise RuntimeError("store not seeded")
    return store_id


def shop_targets(
    unit_of_work: Any,
    clock: Clock,
    fallback: str,
    main_token: str,
    main_url: str,
    report_main: Callable[[], Awaitable[None]],
) -> Any:
    settings = settings_service_factory(clock)

    async def targets() -> list[ShopTarget]:
        found: list[ShopTarget] = []
        main_unreported = False
        async with unit_of_work() as session:
            stores = SqlStoreRepo(session)
            base = get_settings().platform_base_domain
            for store_id in await stores.active_ids():
                token = str(await settings(session).get(TOKEN_KEY, store_id) or "").strip()
                status = TelegramStatusService(SqlBotStatusRepo(session), settings(session))
                unreported = (await status.view(store_id)).webhook == STATE_PENDING
                if store_id == fallback and token == main_token:
                    main_unreported = unreported
                    continue
                slug = await stores.slug_of(store_id)
                host = (
                    urlsplit(main_url).netloc
                    if store_id == fallback
                    else await default_host(stores, base, store_id)
                )
                if usable_token(token) and slug and host:
                    found.append(ShopTarget(store_id, slug, host, token, unreported))
        if main_unreported:
            await report_main()
        return found

    return targets


def status_writers(unit_of_work: Any) -> tuple[Any, Any]:
    async def save(status: BotStatus) -> None:
        async with unit_of_work() as session:
            await SqlBotStatusRepo(session).save(status)

    async def clear(store_id: str) -> None:
        async with unit_of_work() as session:
            await SqlBotStatusRepo(session).delete(store_id)

    return save, clear


def build_fleet(
    unit_of_work: Any, clock: Clock, fallback: str, secret_key: str, bot: Bot, main_url: str
) -> BotFleet:
    save, clear = status_writers(unit_of_work)

    async def report_main() -> None:
        await record_fallback_status(unit_of_work, clock, fallback, bot, main_url)

    def dispatcher_for(store_id: str, bot: Any) -> Any:
        return build_dispatcher(
            bot_services(unit_of_work, TelegramMessenger(bot), clock, store_id=store_id), store_id
        )

    return BotFleet(
        shop_targets(unit_of_work, clock, fallback, bot.token, main_url, report_main),
        Bot,
        dispatcher_for,
        secret_key,
        clock,
        save,
        clear,
    )


async def record_fallback_status(
    unit_of_work: Any, clock: Clock, store_id: str, bot: Bot, url: str
) -> None:
    try:
        me = await bot.me()
        save, _ = status_writers(unit_of_work)
        await save(
            BotStatus(store_id, getattr(me, "username", None), url, STATE_OK, None, clock.now())
        )
    except Exception as exc:
        log.warning("bot status not recorded (%s)", type(exc).__name__)


def should_poll(token: str) -> bool:
    return usable_token(token)


async def idle(stop: asyncio.Event, line: str = IDLE_LINE) -> None:
    log.info(line)
    await stop.wait()


async def reach_telegram(bot: Bot, stop: asyncio.Event, sleep: Any = asyncio.sleep) -> str:
    delay = 1.0
    while not stop.is_set():
        try:
            await bot.me()
            return "ok"
        except TelegramUnauthorizedError:
            return "rejected"
        except (TelegramNetworkError, TelegramServerError, OSError, TimeoutError) as exc:
            log.warning(
                "bot cannot reach Telegram (%s), retrying in %.0fs", type(exc).__name__, delay
            )
            await sleep(delay)
            delay = min(delay * 2, MAX_BACKOFF)
    return "stopped"


def bot_mode(webhook_url: str) -> str:
    return WEBHOOK if webhook_url.strip() else POLLING


def webhook_refusal(webhook_url: str, secret_key: str) -> str | None:
    if webhook_path(webhook_url) is None:
        return WEBHOOK_URL_LINE
    if not usable_secret_key(secret_key):
        return WEBHOOK_SECRET_LINE
    return None


async def clear_webhook(bot: Bot) -> None:
    try:
        await bot.delete_webhook(drop_pending_updates=False)
    except (TelegramNetworkError, TelegramServerError, OSError, TimeoutError) as exc:
        log.warning("bot could not delete the webhook before polling (%s)", type(exc).__name__)


async def run_bot(
    database_url: str,
    stop: asyncio.Event,
    token: str | None = None,
    sleep: Any = asyncio.sleep,
    webhook_url: str = "",
    webhook_port: int = DEFAULT_WEBHOOK_PORT,
    secret_key: str = "",
) -> None:
    token = raw_bot_token() if token is None else token.strip()
    state = token_state(token)
    if state != TOKEN_USABLE:
        await idle(stop, IDLE_LINE if state == TOKEN_MISSING else MALFORMED_LINE)
        return
    webhook_url = webhook_url.strip()
    mode = bot_mode(webhook_url)
    if mode == WEBHOOK:
        refusal = webhook_refusal(webhook_url, secret_key)
        if refusal is not None:
            await idle(stop, refusal)
            return
    bot = Bot(token)
    try:
        reached = await reach_telegram(bot, stop, sleep)
        if reached == "rejected":
            await idle(stop, REJECTED_LINE)
        if reached != "ok":
            return
        engine = build_engine(database_url)
        try:
            unit_of_work = unit_of_work_factory(build_session_factory(engine))
            store_id = await fallback_store_id(unit_of_work)
            dispatcher = build_dispatcher(
                bot_services(unit_of_work, TelegramMessenger(bot), store_id=store_id), store_id
            )
            if mode == WEBHOOK:
                clock = SystemClock()
                await record_fallback_status(unit_of_work, clock, store_id, bot, webhook_url)
                await serve_webhook(
                    dispatcher,
                    bot,
                    webhook_url,
                    webhook_path(webhook_url) or "",
                    webhook_port,
                    webhook_secret(secret_key),
                    stop,
                    fleet=build_fleet(unit_of_work, clock, store_id, secret_key, bot, webhook_url),
                )
            else:
                await clear_webhook(bot)
                log.info("bot starting long polling")
                await dispatcher.start_polling(bot, handle_signals=True)
        finally:
            await engine.dispose()
    finally:
        await bot.session.close()
