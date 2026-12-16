from collections.abc import Callable
from typing import Any

from app.core.accounts.impersonation import ImpersonationService
from app.core.accounts.ports import (
    AccessTokens,
    ImpersonationTokens,
    LoginThrottle,
    PasswordHasher,
)
from app.core.accounts.service import AuthService
from app.core.accounts.staff import StaffService
from app.core.accounts.telegram_link import TelegramLinkService
from app.core.audit.entities import AuditContext
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.flags.service import FlagsService
from app.core.settings.ports import EnvironmentSource
from app.core.settings.service import SettingsService
from app.core.telegram.status import TelegramStatusService
from app.core.tenancy.links import default_webapp_url
from app.infra.db.repos.accounts import (
    SqlRefreshTokenRepo,
    SqlStoreRepo,
    SqlTelegramLinkCodeRepo,
    SqlUserRepo,
)
from app.infra.db.repos.audit import SqlAuditRepo
from app.infra.db.repos.flags import SqlFlagRepo
from app.infra.db.repos.settings import SqlConfigRepo
from app.infra.db.repos.telegram import SqlBotStatusRepo, SqlTelegramChatRepo
from app.infra.environment import ProcessEnvironment
from app.infra.messaging import bot_token
from app.infra.secret_cipher import FernetSecretCipher
from app.settings import get_settings


def audit_service_factory(clock: Clock) -> Callable[..., AuditService]:
    def build(session: Any, context: AuditContext | None = None) -> AuditService:
        return AuditService(SqlAuditRepo(session), clock, context or AuditContext())

    return build


def fallback_slug() -> str:
    return get_settings().tenant_fallback_slug


def settings_service_factory(
    clock: Clock, environment: EnvironmentSource | None = None
) -> Callable[..., SettingsService]:
    audit = audit_service_factory(clock)
    source = environment or ProcessEnvironment()

    app_settings = get_settings()
    cipher = FernetSecretCipher(app_settings.secret_key) if app_settings.secret_key else None

    def build(session: Any, context: AuditContext | None = None) -> SettingsService:
        async def fallback_store() -> str | None:
            slug = fallback_slug()
            store = await SqlStoreRepo(session).get_by_slug(slug) if slug else None
            return store.id if store is not None else None

        async def default_webapp(store_id: str) -> str:
            return await default_webapp_url(
                SqlStoreRepo(session), get_settings().platform_base_domain, store_id
            )

        return SettingsService(
            SqlConfigRepo(session),
            source,
            clock,
            audit(session, context),
            cipher=cipher,
            fallback_store=fallback_store,
            derived={"telegram.webapp_url": default_webapp},
        )

    return build


def shop_token_reader(unit_of_work: Any, clock: Clock) -> Callable[[str], Any]:
    settings = settings_service_factory(clock)

    async def token_of(store_id: str) -> str:
        async with unit_of_work() as session:
            return str(await settings(session).get("telegram.bot_token", store_id) or "")

    return token_of


def auth_service_factory(
    hasher: PasswordHasher,
    access_tokens: AccessTokens,
    clock: Clock,
    throttle: LoginThrottle,
    environment: EnvironmentSource | None = None,
    bot_token: Callable[[], str] = bot_token,
) -> Callable[..., AuthService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock, environment)

    def build(session: Any, context: AuditContext | None = None) -> AuthService:
        return AuthService(
            stores=SqlStoreRepo(session),
            users=SqlUserRepo(session),
            refresh_tokens=SqlRefreshTokenRepo(session),
            hasher=hasher,
            access_tokens=access_tokens,
            clock=clock,
            throttle=throttle,
            audit=audit(session, context),
            settings=settings(session, context),
            bot_token=bot_token,
            telegram_chats=SqlTelegramChatRepo(session),
        )

    return build


def telegram_link_service_factory(
    clock: Clock, throttle: LoginThrottle, environment: EnvironmentSource | None = None
) -> Callable[..., TelegramLinkService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock, environment)

    def build(session: Any, context: AuditContext | None = None) -> TelegramLinkService:
        return TelegramLinkService(
            users=SqlUserRepo(session),
            codes=SqlTelegramLinkCodeRepo(session),
            chats=SqlTelegramChatRepo(session),
            throttle=throttle,
            audit=audit(session, context),
            clock=clock,
            settings=settings(session, context),
        )

    return build


def flags_service_factory(clock: Clock) -> Callable[..., FlagsService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> FlagsService:
        return FlagsService(
            SqlFlagRepo(session), SqlStoreRepo(session), clock, audit(session, context)
        )

    return build


def staff_service_factory(hasher: PasswordHasher, clock: Clock) -> Callable[..., StaffService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> StaffService:
        return StaffService(
            users=SqlUserRepo(session),
            refresh_tokens=SqlRefreshTokenRepo(session),
            hasher=hasher,
            audit=audit(session, context),
            clock=clock,
        )

    return build


def impersonation_service_factory(
    tokens: ImpersonationTokens, clock: Clock, environment: EnvironmentSource | None = None
) -> Callable[..., ImpersonationService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock, environment)

    def build(session: Any, context: AuditContext | None = None) -> ImpersonationService:
        return ImpersonationService(
            users=SqlUserRepo(session),
            tokens=tokens,
            audit=audit(session, context),
            settings=settings(session, context),
            clock=clock,
        )

    return build


def telegram_status_factory(clock: Clock) -> Callable[..., TelegramStatusService]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> TelegramStatusService:
        return TelegramStatusService(SqlBotStatusRepo(session), settings(session, context))

    return build
