from collections.abc import Callable
from typing import Any

from app.core.accounts.ports import AccessTokens, LoginThrottle, PasswordHasher
from app.core.accounts.service import AuthService
from app.core.clock import Clock
from app.infra.db.repos.accounts import SqlRefreshTokenRepo, SqlStoreRepo, SqlUserRepo


def auth_service_factory(
    hasher: PasswordHasher,
    access_tokens: AccessTokens,
    clock: Clock,
    throttle: LoginThrottle,
) -> Callable[[Any], AuthService]:
    def build(session: Any) -> AuthService:
        return AuthService(
            stores=SqlStoreRepo(session),
            users=SqlUserRepo(session),
            refresh_tokens=SqlRefreshTokenRepo(session),
            hasher=hasher,
            access_tokens=access_tokens,
            clock=clock,
            throttle=throttle,
        )

    return build
