import asyncio
import logging
import signal

from app.infra.log_redaction import install_token_redaction
from app.infra.messaging import build_messenger, close_messenger, raw_bot_token
from app.infra.worker import build_worker
from app.settings import get_settings


async def run() -> None:
    messenger = build_messenger()
    worker, engine = build_worker(get_settings().database_url, messenger=messenger)
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, worker.stop)
    logging.getLogger("app.worker").info("worker starting id=%s", worker.worker_id)
    try:
        await worker.run_forever()
    finally:
        await close_messenger(messenger)
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    install_token_redaction((raw_bot_token(),))
    asyncio.run(run())


if __name__ == "__main__":
    main()
