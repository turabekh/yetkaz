import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError, TelegramServerError, TelegramUnauthorizedError

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.core.accounts.ports import LoginThrottle
from app.core.accounts.telegram_link import TelegramLinkService
from app.core.clock import Clock, SystemClock
from app.core.messaging.ports import Messenger
from app.core.telegram.service import CallbackService, TelegramChatService
from app.core.voice.intake import VoiceIntakeService
from app.infra.accounts import settings_service_factory, telegram_link_service_factory
from app.infra.addresses import address_draft_scope
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.couriers import courier_tap_scope
from app.infra.db.engine import build_engine, build_session_factory, unit_of_work_factory
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramChatRepo, SqlTelegramUsers
from app.infra.messaging import (
    TOKEN_MISSING,
    TOKEN_USABLE,
    raw_bot_token,
    token_state,
    usable_token,
)
from app.infra.picking import order_cancel_tap_scope, substitution_tap_scope
from app.infra.telegram.messenger import TelegramMessenger
from app.infra.voice import voice_intake_factory
from app.infra.voice_proposals import proposal_tap_scope
from app.infra.worker import main_store

log = logging.getLogger("app.bot")
IDLE_LINE = "bot idle: TELEGRAM_BOT_TOKEN not set"
MALFORMED_LINE = "bot idle: TELEGRAM_BOT_TOKEN set but malformed"
REJECTED_LINE = "bot idle: token rejected by Telegram"
MAX_BACKOFF = 60.0


def chat_scope(unit_of_work: Any, clock: Clock) -> Any:
    settings = settings_service_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[TelegramChatService]:
        async with unit_of_work() as session:
            store_id = await main_store(session)
            if store_id is None:
                raise RuntimeError("store not seeded")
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


def link_scope(unit_of_work: Any, clock: Clock, throttle: LoginThrottle) -> Any:
    build = telegram_link_service_factory(clock, throttle)

    @asynccontextmanager
    async def scope() -> AsyncIterator[TelegramLinkService]:
        async with unit_of_work() as session:
            yield build(session)

    return scope


def voice_intake_scope(unit_of_work: Any, clock: Clock) -> Any:
    build = voice_intake_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[VoiceIntakeService]:
        async with unit_of_work() as session:
            store_id = await main_store(session)
            if store_id is None:
                raise RuntimeError("store not seeded")
            yield build(session, store_id)

    return scope


def bot_services(
    unit_of_work: Any,
    messenger: Messenger,
    clock: Clock | None = None,
    throttle: LoginThrottle | None = None,
) -> BotServices:
    clock = clock or SystemClock()
    return BotServices(
        chat_scope(unit_of_work, clock),
        messenger,
        link_scope(unit_of_work, clock, throttle or InMemoryLoginThrottle()),
        address_draft_scope(unit_of_work, clock),
        substitution_tap_scope(unit_of_work, clock),
        courier_tap_scope(unit_of_work, clock),
        order_cancel_tap_scope(unit_of_work, clock),
        voice_intake_scope(unit_of_work, clock),
        proposal_tap_scope(unit_of_work, clock),
    )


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


async def run_bot(
    database_url: str,
    stop: asyncio.Event,
    token: str | None = None,
    sleep: Any = asyncio.sleep,
) -> None:
    token = raw_bot_token() if token is None else token.strip()
    state = token_state(token)
    if state != TOKEN_USABLE:
        await idle(stop, IDLE_LINE if state == TOKEN_MISSING else MALFORMED_LINE)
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
            dispatcher = build_dispatcher(bot_services(unit_of_work, TelegramMessenger(bot)))
            log.info("bot starting long polling")
            await dispatcher.start_polling(bot, handle_signals=True)
        finally:
            await engine.dispose()
    finally:
        await bot.session.close()
