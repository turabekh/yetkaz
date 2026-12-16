import asyncio
import logging
import signal

from app.core.clock import SystemClock
from app.infra.accounts import shop_token_reader
from app.infra.db.engine import build_engine, build_session_factory, unit_of_work_factory
from app.infra.log_redaction import install_token_redaction
from app.infra.messaging import MessengerPool, raw_bot_token
from app.infra.worker import build_worker
from app.settings import get_settings


async def run() -> None:
    clock = SystemClock()
    token_engine = build_engine(get_settings().database_url)
    messengers = MessengerPool(
        shop_token_reader(unit_of_work_factory(build_session_factory(token_engine)), clock)
    )
    worker, engine = build_worker(get_settings().database_url, clock=clock, messenger=messengers)
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, worker.stop)
    logging.getLogger("app.worker").info("worker starting id=%s", worker.worker_id)
    try:
        await worker.run_forever()
    finally:
        await messengers.close()
        await token_engine.dispose()
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    install_token_redaction((raw_bot_token(),))
    asyncio.run(run())


if __name__ == "__main__":
    main()
