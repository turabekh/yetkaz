import asyncio
import hashlib
import hmac
import logging
from typing import Any
from urllib.parse import urlsplit

from aiogram import Bot, Dispatcher
from aiogram.webhook.aiohttp_server import SimpleRequestHandler
from aiohttp import web

from app.core.telegram.status import SHOP_WEBHOOK_PREFIX

log = logging.getLogger("app.bot")
HEALTH_PATH = "/healthz"
SECRET_PURPOSE = b"yetkaz.telegram.webhook.v1"
WEBHOOK_HOST = "0.0.0.0"
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


def webhook_secret(secret_key: str) -> str:
    return hmac.new(secret_key.encode(), SECRET_PURPOSE, hashlib.sha256).hexdigest()


def webhook_path(url: str) -> str | None:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname:
        return None
    if parts.query or parts.fragment:
        return None
    path = parts.path
    if path in ("", "/", HEALTH_PATH) or any(mark in path for mark in "{}"):
        return None
    return path


async def health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


def shop_webhook_handler(fleet: Any, handle_in_background: bool = True) -> Any:
    tasks: set[asyncio.Task[Any]] = set()

    async def handle(request: web.Request) -> web.Response:
        entry = fleet.by_slug(request.match_info["slug"])
        if entry is None:
            return web.Response(status=404)
        given = request.headers.get(SECRET_HEADER, "")
        if not hmac.compare_digest(given.encode(), entry.secret.encode()):
            return web.Response(status=403)
        try:
            update = await request.json()
        except ValueError:
            return web.Response(status=400)
        feeding = entry.dispatcher.feed_webhook_update(entry.bot, update)
        if handle_in_background:
            task = asyncio.create_task(feeding)
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        else:
            await feeding
        return web.json_response({})

    return handle


def build_webhook_app(
    dispatcher: Dispatcher,
    bot: Bot,
    path: str,
    secret: str,
    handle_in_background: bool = True,
    fleet: Any = None,
) -> web.Application:
    if not secret:
        raise ValueError("webhook secret must not be empty")
    application = web.Application()
    application.router.add_get(HEALTH_PATH, health)
    handler = SimpleRequestHandler(
        dispatcher, bot, handle_in_background=handle_in_background, secret_token=secret
    )
    handler.register(application, path=path)
    if fleet is not None:
        application.router.add_post(
            SHOP_WEBHOOK_PREFIX + "/{slug}", shop_webhook_handler(fleet, handle_in_background)
        )
    return application


async def serve_webhook(
    dispatcher: Dispatcher,
    bot: Bot,
    url: str,
    path: str,
    port: int,
    secret: str,
    stop: asyncio.Event,
    fleet: Any = None,
) -> None:
    runner = web.AppRunner(build_webhook_app(dispatcher, bot, path, secret, fleet=fleet))
    await runner.setup()
    syncing: asyncio.Task[None] | None = None
    try:
        await web.TCPSite(runner, WEBHOOK_HOST, port).start()
        await bot.set_webhook(
            url,
            secret_token=secret,
            drop_pending_updates=False,
            allowed_updates=dispatcher.resolve_used_update_types(),
        )
        log.info("bot serving webhook on port %s path %s", port, path)
        if fleet is not None:
            syncing = asyncio.create_task(fleet.run(stop))
        await stop.wait()
    finally:
        if syncing is not None:
            syncing.cancel()
            await asyncio.gather(syncing, return_exceptions=True)
        if fleet is not None:
            await fleet.close_all()
        await runner.cleanup()
