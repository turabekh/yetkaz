from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    OPERATOR = "operator"
    PICKER = "picker"
    COURIER = "courier"
    CASHIER = "cashier"
    CUSTOMER = "customer"


STAFF_ROLES = frozenset(
    {Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.PICKER, Role.COURIER, Role.CASHIER}
)
CUSTOMER_ROLES = frozenset({Role.CUSTOMER})
ADMIN_ROLES = frozenset({Role.OWNER, Role.ADMIN})
ROLE_ORDER = tuple(role for role in Role if role in STAFF_ROLES)
STAFF_LOCALES = ("uz", "ru")


@dataclass(frozen=True)
class Store:
    id: str
    name: str
    slug: str
    active: bool = True


@dataclass
class User:
    id: str
    store_id: str
    username: str | None
    password_hash: str
    roles: tuple[Role, ...]
    active: bool = True
    locale: str = "uz"
    phone: str | None = None
    full_name: str | None = None
    telegram_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class AccessClaims:
    user_id: str
    store_id: str
    roles: frozenset[Role]
    expires_at: datetime
    impersonator_id: str | None = None

    def has_any(self, roles: frozenset[Role]) -> bool:
        return bool(self.roles & roles)


@dataclass
class RefreshToken:
    id: str
    store_id: str
    user_id: str
    token_hash: str
    expires_at: datetime
    revoked_at: datetime | None = None


@dataclass(frozen=True)
class Session:
    user: User
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime
    roles: frozenset[Role] = field(default_factory=frozenset)


@dataclass(frozen=True)
class ThrottleLimits:
    max_per_username: int
    max_per_ip: int
    window: timedelta


@dataclass(frozen=True)
class ImpersonationClaims:
    actor_id: str
    target_id: str
    store_id: str
    expires_at: datetime


@dataclass(frozen=True)
class ImpersonationGrant:
    token: str
    expires_at: datetime
    target: User


def is_staff(user: User) -> bool:
    return bool(STAFF_ROLES & set(user.roles))


def is_customer(user: User) -> bool:
    return Role.CUSTOMER in user.roles


@dataclass(frozen=True)
class TelegramIdentity:
    telegram_id: int
    first_name: str
    last_name: str
    language_code: str


@dataclass
class TelegramLinkCode:
    id: str
    store_id: str
    user_id: str
    code_hash: str
    expires_at: datetime
    created_at: datetime
    used_at: datetime | None = None


@dataclass(frozen=True)
class IssuedLinkCode:
    code: str
    expires_at: datetime
    deep_link: str | None


@dataclass(frozen=True)
class TelegramPublicInfo:
    bot_username: str | None
    webapp_enabled: bool
