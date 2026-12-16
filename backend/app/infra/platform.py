from collections.abc import Callable
from typing import Any

from app.core.accounts.ports import LoginThrottle, PasswordHasher
from app.core.clock import Clock
from app.core.tenancy.platform import PlatformService, PlatformTokens
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.accounts import SqlRefreshTokenRepo, SqlUserRepo
from app.infra.db.repos.platform import SqlPlatformAdminRepo, SqlShopRepo


def platform_service_factory(
    hasher: PasswordHasher,
    tokens: PlatformTokens,
    clock: Clock,
    throttle: LoginThrottle,
    tenant_cache: Any,
    base_domain: str,
    platform_host: str,
) -> Callable[[Any], PlatformService]:
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any) -> PlatformService:
        return PlatformService(
            admins=SqlPlatformAdminRepo(session),
            shops=SqlShopRepo(session, tenant_cache),
            users=SqlUserRepo(session),
            refresh_tokens=SqlRefreshTokenRepo(session),
            hasher=hasher,
            tokens=tokens,
            throttle=throttle,
            audit=audit(session),
            settings=settings(session),
            clock=clock,
            base_domain=base_domain,
            platform_host=platform_host,
        )

    return build
