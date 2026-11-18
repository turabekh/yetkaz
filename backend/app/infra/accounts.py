from collections.abc import Callable
from typing import Any

from app.core.accounts.ports import AccessTokens, LoginThrottle, PasswordHasher
from app.core.accounts.service import AuthService
from app.core.audit.entities import AuditContext
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.infra.db.repos.accounts import SqlRefreshTokenRepo, SqlStoreRepo, SqlUserRepo
from app.infra.db.repos.audit import SqlAuditRepo


def audit_service_factory(clock: Clock) -> Callable[..., AuditService]:
    def build(session: Any, context: AuditContext | None = None) -> AuditService:
        return AuditService(SqlAuditRepo(session), clock, context or AuditContext())

    return build


def auth_service_factory(
    hasher: PasswordHasher,
    access_tokens: AccessTokens,
    clock: Clock,
    throttle: LoginThrottle,
) -> Callable[..., AuthService]:
    audit = audit_service_factory(clock)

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
        )

    return build
