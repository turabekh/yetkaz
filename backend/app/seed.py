import asyncio
import json
import logging
import secrets
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.accounts.entities import Role
from app.core.accounts.errors import PasswordTooShort
from app.core.accounts.service import MIN_PASSWORD_LENGTH, AuthService
from app.core.accounts.staff import StaffService
from app.core.catalog.seeding import CatalogSeeder, DemoCategory, demo_catalog_from_dict
from app.core.errors import DomainError
from app.infra.db.repos.catalog import SqlCategoryRepo, SqlProductRepo
from app.settings import PLACEHOLDER_OWNER_PASSWORD, AppSettings, get_settings

logger = logging.getLogger("app.seed")

DEMO_CATALOG_PATH = Path(__file__).with_name("seed_catalog.json")
DEMO_STAFF_ROLES = (Role.ADMIN, Role.OPERATOR, Role.PICKER, Role.COURIER, Role.CASHIER)


@dataclass
class DemoSeedResult:
    staff_created: list[str] = field(default_factory=list)
    categories_created: int = 0
    products_created: int = 0


def demo_staff_username(role: Role) -> str:
    return f"demo.{role.value}"


def load_demo_catalog(path: Path = DEMO_CATALOG_PATH) -> tuple[DemoCategory, ...]:
    return demo_catalog_from_dict(json.loads(path.read_text(encoding="utf-8")))


def demo_staff_password(configured: str) -> str:
    if len(configured) >= MIN_PASSWORD_LENGTH:
        return configured
    if configured:
        logger.warning("DEMO_STAFF_PASSWORD is shorter than 12 characters; using random passwords")
    return secrets.token_urlsafe(24)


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
    if settings.owner_password == PLACEHOLDER_OWNER_PASSWORD and settings.secure_cookies:
        logger.error("OWNER_PASSWORD is the example value; the owner account was not seeded")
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


async def seed_platform_admin_safely(
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]],
    platform_service: Callable[[Any], Any],
    settings: AppSettings,
) -> bool:
    if not settings.platform_admin_username or not settings.platform_admin_password:
        return False
    try:
        async with unit_of_work() as session:
            return await platform_service(session).ensure_admin(
                settings.platform_admin_username, settings.platform_admin_password
            )
    except PasswordTooShort:
        logger.error("PLATFORM_ADMIN_PASSWORD is shorter than 12 characters; admin not seeded")
    except Exception:
        logger.exception("seeding the platform admin failed")
    return False


async def seed_demo_staff(
    staff: StaffService, store_id: str, owner_id: str, configured_password: str
) -> list[str]:
    created: list[str] = []
    for role in DEMO_STAFF_ROLES:
        username = demo_staff_username(role)
        if await staff.users.get_by_username(store_id, username) is not None:
            continue
        password = demo_staff_password(configured_password)
        await staff.create(store_id, owner_id, username, password, [role])
        created.append(username)
    return created


async def seed_demo(
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]],
    auth_service: Callable[[Any], AuthService],
    staff_service: Callable[[Any], StaffService],
    settings: AppSettings,
    catalog: tuple[DemoCategory, ...] | None = None,
) -> DemoSeedResult:
    catalog = load_demo_catalog() if catalog is None else catalog
    result = DemoSeedResult()
    async with unit_of_work() as session:
        owner = await auth_service(session).ensure_store_and_owner(
            settings.owner_username, settings.owner_password
        )
        result.staff_created = await seed_demo_staff(
            staff_service(session), owner.store_id, owner.id, settings.demo_staff_password
        )
        seeded = await CatalogSeeder(SqlCategoryRepo(session), SqlProductRepo(session)).seed(
            owner.store_id, catalog
        )
    result.categories_created = seeded.categories_created
    result.products_created = seeded.products_created
    return result


def log_demo_result(result: DemoSeedResult, settings: AppSettings) -> None:
    logger.info(
        "demo seed: %d staff, %d categories, %d products created",
        len(result.staff_created),
        result.categories_created,
        result.products_created,
    )
    if result.staff_created and len(settings.demo_staff_password) < MIN_PASSWORD_LENGTH:
        logger.info(
            "demo staff %s got random passwords; reset them from /admin/staff",
            ", ".join(result.staff_created),
        )


async def main() -> int:
    from app.main import create_app

    settings = get_settings()
    application = create_app()
    state = application.state
    try:
        if not await seed_owner_safely(state.unit_of_work, state.auth_service, settings):
            return 1
        try:
            result = await seed_demo(
                state.unit_of_work, state.auth_service, state.staff_service, settings
            )
        except (IntegrityError, DomainError):
            logger.error("another seed ran at the same time; run make seed again")
            return 1
        log_demo_result(result, settings)
    finally:
        await state.engine.dispose()
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(asyncio.run(main()))
