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
from app.core.audit.entities import AuditContext
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.flags.service import FlagsService
from app.core.settings.ports import EnvironmentSource
from app.core.settings.service import SettingsService
from app.infra.db.repos.accounts import SqlRefreshTokenRepo, SqlStoreRepo, SqlUserRepo
from app.infra.db.repos.audit import SqlAuditRepo
from app.infra.db.repos.flags import SqlFlagRepo
from app.infra.db.repos.settings import SqlConfigRepo
from app.infra.environment import ProcessEnvironment


def audit_service_factory(clock: Clock) -> Callable[..., AuditService]:
    def build(session: Any, context: AuditContext | None = None) -> AuditService:
        return AuditService(SqlAuditRepo(session), clock, context or AuditContext())

    return build


def settings_service_factory(
    clock: Clock, environment: EnvironmentSource | None = None
) -> Callable[..., SettingsService]:
    audit = audit_service_factory(clock)
    source = environment or ProcessEnvironment()

    def build(session: Any, context: AuditContext | None = None) -> SettingsService:
        return SettingsService(SqlConfigRepo(session), source, clock, audit(session, context))

    return build


def auth_service_factory(
    hasher: PasswordHasher,
    access_tokens: AccessTokens,
    clock: Clock,
    throttle: LoginThrottle,
    environment: EnvironmentSource | None = None,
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
