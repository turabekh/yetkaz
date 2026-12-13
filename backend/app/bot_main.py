import asyncio
import logging
import signal

from app.infra.bot import run_bot
from app.infra.log_redaction import install_token_redaction
from app.infra.messaging import raw_bot_token
from app.settings import get_settings


async def run() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)
    settings = get_settings()
    await run_bot(
        settings.database_url,
        stop,
        webhook_url=settings.telegram_webhook_url,
        webhook_port=settings.telegram_webhook_port,
        secret_key=settings.secret_key,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    install_token_redaction((raw_bot_token(),))
    asyncio.run(run())


if __name__ == "__main__":
    main()
