import asyncio
import hashlib
import hmac
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from aiogram.exceptions import TelegramUnauthorizedError

from app.core.clock import Clock
from app.core.telegram.status import (
    ERROR_FAILED,
    ERROR_REJECTED,
    SHOP_WEBHOOK_PREFIX,
    STATE_ERROR,
    STATE_OK,
    BotStatus,
)

log = logging.getLogger("app.bot")
SHOP_SECRET_PURPOSE = b"yetkaz.telegram.webhook.shop.v1:"
SYNC_SECONDS = 60.0
RETRY_SECONDS = 60.0
MAX_RETRY_SECONDS = 3600.0


def shop_webhook_secret(secret_key: str, store_id: str) -> str:
    return hmac.new(
        secret_key.encode(), SHOP_SECRET_PURPOSE + store_id.encode(), hashlib.sha256
    ).hexdigest()


def shop_webhook_url(host: str, slug: str) -> str:
    return f"https://{host}{SHOP_WEBHOOK_PREFIX}/{slug}"


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class ShopTarget:
    store_id: str
    slug: str
    host: str
    token: str
    unreported: bool = False


@dataclass
class ShopBot:
    store_id: str
    slug: str
    bot: Any
    dispatcher: Any
    fingerprint: str
    secret: str
    url: str
    username: str | None


@dataclass
class Failure:
    fingerprint: str
    retry_at: datetime
    delay: float


class BotFleet:
    def __init__(
        self,
        targets: Callable[[], Awaitable[list[ShopTarget]]],
        build_bot: Callable[[str], Any],
        build_dispatcher: Callable[[str, Any], Any],
        secret_key: str,
        clock: Clock,
        save_status: Callable[[BotStatus], Awaitable[None]],
        clear_status: Callable[[str], Awaitable[None]],
    ) -> None:
        self.targets = targets
        self.build_bot = build_bot
        self.build_dispatcher = build_dispatcher
        self.secret_key = secret_key
        self.clock = clock
        self.save_status = save_status
        self.clear_status = clear_status
        self.bots: dict[str, ShopBot] = {}
        self.failures: dict[str, Failure] = {}

    def by_slug(self, slug: str) -> ShopBot | None:
        for entry in self.bots.values():
            if entry.slug == slug:
                return entry
        return None

    async def sync(self) -> None:
        wanted = {target.store_id: target for target in await self.targets()}
        for store_id in [known for known in self.bots if known not in wanted]:
            await self.guarded(self.remove(store_id), self.bots[store_id].slug)
        for store_id in [known for known in self.failures if known not in wanted]:
            del self.failures[store_id]
            await self.guarded(self.clear_status(store_id), store_id)
        for target in wanted.values():
            await self.guarded(self.ensure(target), target.slug)

    async def guarded(self, step: Awaitable[None], slug: str) -> None:
        try:
            await step
        except Exception as exc:
            log.warning("bot fleet step failed for shop %s (%s)", slug, type(exc).__name__)

    async def ensure(self, target: ShopTarget) -> None:
        mark = fingerprint(target.token)
        url = shop_webhook_url(target.host, target.slug)
        current = self.bots.get(target.store_id)
        if current and (current.fingerprint, current.url, current.slug) == (mark, url, target.slug):
            if target.unreported:
                await self.save_ok(current)
            return
        failure = self.failures.get(target.store_id)
        waiting = failure is not None and self.clock.now() < failure.retry_at
        if failure and failure.fingerprint == mark and waiting and not target.unreported:
            return
        if current is not None:
            del self.bots[target.store_id]
            await self.close(current.bot)
        await self.register(target, mark, url, failure if failure else None)

    async def register(
        self, target: ShopTarget, mark: str, url: str, failure: Failure | None
    ) -> None:
        bot = self.build_bot(target.token)
        secret = shop_webhook_secret(self.secret_key, target.store_id)
        try:
            me = await bot.get_me()
            dispatcher = self.build_dispatcher(target.store_id, bot)
            await bot.set_webhook(
                url,
                secret_token=secret,
                drop_pending_updates=False,
                allowed_updates=dispatcher.resolve_used_update_types(),
            )
        except Exception as exc:
            await self.close(bot)
            await self.failed(target, mark, url, failure, exc)
            return
        self.failures.pop(target.store_id, None)
        entry = ShopBot(
            target.store_id,
            target.slug,
            bot,
            dispatcher,
            mark,
            secret,
            url,
            getattr(me, "username", None),
        )
        self.bots[target.store_id] = entry
        log.info("bot registered for shop %s", target.slug)
        await self.save_ok(entry)

    async def save_ok(self, entry: ShopBot) -> None:
        await self.save_status(
            BotStatus(entry.store_id, entry.username, entry.url, STATE_OK, None, self.clock.now())
        )

    async def failed(
        self, target: ShopTarget, mark: str, url: str, failure: Failure | None, exc: Exception
    ) -> None:
        repeated = failure is not None and failure.fingerprint == mark
        delay = min(failure.delay * 2, MAX_RETRY_SECONDS) if repeated and failure else RETRY_SECONDS
        now = self.clock.now()
        self.failures[target.store_id] = Failure(mark, now + timedelta(seconds=delay), delay)
        rejected = isinstance(exc, TelegramUnauthorizedError)
        if not repeated:
            log.warning(
                "bot for shop %s skipped: %s",
                target.slug,
                "token rejected by Telegram" if rejected else type(exc).__name__,
            )
        await self.save_status(
            BotStatus(
                target.store_id,
                None,
                url,
                STATE_ERROR,
                ERROR_REJECTED if rejected else ERROR_FAILED,
                now,
            )
        )

    async def remove(self, store_id: str) -> None:
        entry = self.bots.pop(store_id)
        try:
            await entry.bot.delete_webhook(drop_pending_updates=False)
        except Exception as exc:
            log.warning(
                "bot for shop %s could not delete its webhook (%s)", entry.slug, type(exc).__name__
            )
        await self.close(entry.bot)
        log.info("bot removed for shop %s", entry.slug)
        await self.clear_status(store_id)

    async def close(self, bot: Any) -> None:
        try:
            await bot.session.close()
        except Exception as exc:
            log.warning("bot session close failed (%s)", type(exc).__name__)

    async def close_all(self) -> None:
        for entry in list(self.bots.values()):
            await self.close(entry.bot)
        self.bots.clear()

    async def run(self, stop: asyncio.Event, interval: float = SYNC_SECONDS) -> None:
        while not stop.is_set():
            try:
                await self.sync()
            except Exception as exc:
                log.warning("bot fleet sync failed (%s)", type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), interval)
            except TimeoutError:
                continue
