from datetime import UTC, datetime

import jwt

from app.core.accounts.entities import AccessClaims, Role, User
from app.core.accounts.errors import SessionExpired

ALGORITHM = "HS256"
ACCESS_TYPE = "access"


class JwtAccessTokens:
    def __init__(self, secret: str) -> None:
        self.secret = secret

    def issue(self, user: User, expires_at: datetime) -> str:
        claims = {
            "sub": user.id,
            "store": user.store_id,
            "roles": list(user.roles),
            "typ": ACCESS_TYPE,
            "exp": int(expires_at.timestamp()),
        }
        return jwt.encode(claims, self.secret, algorithm=ALGORITHM)

    def decode(self, token: str, now: datetime) -> AccessClaims:
        try:
            claims = jwt.decode(
                token,
                self.secret,
                algorithms=[ALGORITHM],
                options={"verify_exp": False, "require": ["sub", "store", "roles", "exp"]},
            )
            expires_at = datetime.fromtimestamp(int(claims["exp"]), UTC)
            roles = frozenset(Role(role) for role in claims["roles"])
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise SessionExpired() from exc
        if claims.get("typ") != ACCESS_TYPE or expires_at <= now:
            raise SessionExpired()
        return AccessClaims(str(claims["sub"]), str(claims["store"]), roles, expires_at)
