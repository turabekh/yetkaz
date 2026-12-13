import asyncio
import hashlib
import hmac
import logging
from urllib.parse import urlsplit

from aiogram import Bot, Dispatcher
from aiogram.webhook.aiohttp_server import SimpleRequestHandler
from aiohttp import web

log = logging.getLogger("app.bot")
HEALTH_PATH = "/healthz"
SECRET_PURPOSE = b"yetkaz.telegram.webhook.v1"
WEBHOOK_HOST = "0.0.0.0"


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


def build_webhook_app(
    dispatcher: Dispatcher,
    bot: Bot,
    path: str,
    secret: str,
    handle_in_background: bool = True,
) -> web.Application:
    if not secret:
        raise ValueError("webhook secret must not be empty")
    application = web.Application()
    application.router.add_get(HEALTH_PATH, health)
    handler = SimpleRequestHandler(
        dispatcher, bot, handle_in_background=handle_in_background, secret_token=secret
    )
    handler.register(application, path=path)
    return application


async def serve_webhook(
    dispatcher: Dispatcher,
    bot: Bot,
    url: str,
    path: str,
    port: int,
    secret: str,
    stop: asyncio.Event,
) -> None:
    runner = web.AppRunner(build_webhook_app(dispatcher, bot, path, secret))
    await runner.setup()
    try:
        await web.TCPSite(runner, WEBHOOK_HOST, port).start()
        await bot.set_webhook(
            url,
            secret_token=secret,
            drop_pending_updates=False,
            allowed_updates=dispatcher.resolve_used_update_types(),
        )
        log.info("bot serving webhook on port %s path %s", port, path)
        await stop.wait()
    finally:
        await runner.cleanup()
