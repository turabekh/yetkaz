import asyncio
import logging
import signal

from app.infra.worker import build_worker
from app.settings import get_settings


async def run() -> None:
    worker, engine = build_worker(get_settings().database_url)
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, worker.stop)
    logging.getLogger("app.worker").info("worker starting id=%s", worker.worker_id)
    try:
        await worker.run_forever()
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())


if __name__ == "__main__":
    main()
