import asyncio
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from app.core.accounts.errors import PasswordTooShort
from app.core.accounts.service import AuthService
from app.settings import AppSettings, get_settings

logger = logging.getLogger("app.seed")


async def ensure_store_and_owner(
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]],
    auth_service: Callable[[Any], AuthService],
    username: str,
    password: str,
) -> None:
    async with unit_of_work() as session:
        await auth_service(session).ensure_store_and_owner(username, password)


async def seed_owner_safely(
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]],
    auth_service: Callable[[Any], AuthService],
    settings: AppSettings,
) -> bool:
    if not settings.owner_password:
        logger.error("OWNER_PASSWORD is not set; the owner account was not seeded")
        return False
    try:
        await ensure_store_and_owner(
            unit_of_work, auth_service, settings.owner_username, settings.owner_password
        )
    except PasswordTooShort:
        logger.error("OWNER_PASSWORD is shorter than 12 characters; the owner was not seeded")
        return False
    except Exception:
        logger.exception("seeding the owner account failed")
        return False
    return True


async def main() -> int:
    from app.main import create_app

    settings = get_settings()
    application = create_app()
    try:
        ok = await seed_owner_safely(
            application.state.unit_of_work, application.state.auth_service, settings
        )
    finally:
        await application.state.engine.dispose()
    return 0 if ok else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(asyncio.run(main()))
