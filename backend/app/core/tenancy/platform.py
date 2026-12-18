import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol

from app.core.accounts.entities import Role, Store, ThrottleLimits, User
from app.core.accounts.ports import LoginThrottle, PasswordHasher, RefreshTokenRepo, UserRepo
from app.core.accounts.service import (
    MIN_PASSWORD_LENGTH,
    check_password_rule,
    normalise_username,
)
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.errors import Conflict, DomainError, NotFound, ValidationFailed
from app.core.ids import new_id
from app.core.settings.registry import REGISTRY
from app.core.settings.service import SettingsService
from app.core.tenancy.resolver import base_domain_label, normalise_host

PLATFORM_SESSION_HOURS = 12
PLATFORM_THROTTLE_PREFIX = "platform:"
SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,30}[a-z0-9]$")
HOST_PATTERN = re.compile(
    r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$"
)
RESERVED_SLUGS = frozenset({"www", "api", "admin", "platform", "app", "static", "mail", "main"})
NAME_MAX = 200
ORDERS_WINDOW_DAYS = 30


class PlatformAuthRequired(DomainError):
    code = "platform.auth_required"
    status = 401
    default_message = "Sign in as a platform admin."


class PlatformBadCredentials(DomainError):
    code = "platform.bad_credentials"
    status = 401
    default_message = "Username or password is wrong."


class PlatformTooManyAttempts(DomainError):
    code = "auth.too_many_attempts"
    status = 429
    default_message = "Too many failed sign-in attempts. Try again later."


class PlatformNotHere(NotFound):
    code = "platform.not_here"
    default_message = "Not found."


class ShopNotFound(NotFound):
    code = "platform.shop_not_found"
    default_message = "No such shop."


class SlugTaken(Conflict):
    code = "platform.slug_taken"
    default_message = "A shop with this slug already exists."


class HostTaken(Conflict):
    code = "platform.host_taken"
    default_message = "This address already belongs to a shop."


class OwnerMissing(Conflict):
    code = "platform.owner_missing"
    default_message = "The shop has no owner account."


@dataclass(frozen=True)
class PlatformAdminAccount:
    id: str
    username: str
    password_hash: str
    active: bool = True


@dataclass(frozen=True)
class ShopDomain:
    id: str
    host: str


@dataclass(frozen=True)
class ShopCounts:
    products: int = 0
    customers: int = 0
    orders_30d: int = 0


@dataclass(frozen=True)
class ShopRecord:
    id: str
    slug: str
    name: str
    active: bool
    created_at: datetime


@dataclass(frozen=True)
class Shop:
    id: str
    slug: str
    name: str
    active: bool
    created_at: datetime
    domains: tuple[ShopDomain, ...]
    default_host: str | None
    owner_username: str | None
    counts: ShopCounts


@dataclass(frozen=True)
class PlatformSession:
    admin: PlatformAdminAccount
    token: str
    expires_at: datetime


class PlatformTokens(Protocol):
    def issue(self, admin_id: str, expires_at: datetime) -> str: ...

    def decode(self, token: str, now: datetime) -> str | None: ...


class PlatformAdminRepo(Protocol):
    async def get(self, admin_id: str) -> PlatformAdminAccount | None: ...

    async def get_by_username(self, username: str) -> PlatformAdminAccount | None: ...

    async def add(self, admin: PlatformAdminAccount) -> None: ...


class ShopRepo(Protocol):
    async def every(self) -> list[ShopRecord]: ...

    async def get(self, shop_id: str) -> ShopRecord | None: ...

    async def slug_exists(self, slug: str) -> bool: ...

    async def add(self, store: Store) -> None: ...

    async def update(self, shop_id: str, name: str, active: bool) -> None: ...

    async def domains(self, shop_id: str) -> list[ShopDomain]: ...

    async def add_domain(self, shop_id: str, host: str) -> None: ...

    async def remove_domain(self, shop_id: str, domain_id: str) -> str | None: ...

    async def counts(self, shop_id: str, orders_since: datetime) -> ShopCounts: ...

    async def owner(self, shop_id: str) -> User | None: ...


def platform_throttle_limits() -> ThrottleLimits:
    return ThrottleLimits(
        max_per_username=REGISTRY["auth.login_max_failures_per_username"].default,
        max_per_ip=REGISTRY["auth.login_max_failures_per_ip"].default,
        window=timedelta(minutes=REGISTRY["auth.login_failure_window_minutes"].default),
    )


def check_slug(raw: str) -> str:
    slug = raw.strip()
    if not SLUG_PATTERN.fullmatch(slug):
        raise ValidationFailed(fields={"slug": "invalid"})
    if slug in RESERVED_SLUGS:
        raise ValidationFailed(fields={"slug": "reserved"})
    return slug


def check_name(raw: str) -> str:
    name = raw.strip()
    if not name or len(name) > NAME_MAX:
        raise ValidationFailed(fields={"name": "invalid"})
    return name


@dataclass
class PlatformService:
    admins: PlatformAdminRepo
    shops: ShopRepo
    users: UserRepo
    refresh_tokens: RefreshTokenRepo
    hasher: PasswordHasher
    tokens: PlatformTokens
    throttle: LoginThrottle
    audit: AuditService
    settings: SettingsService
    clock: Clock
    base_domain: str = ""
    platform_host: str = ""

    async def ensure_admin(self, username: str, password: str) -> bool:
        name = normalise_username(username)
        if not name or not password:
            return False
        check_password_rule(password, MIN_PASSWORD_LENGTH)
        if await self.admins.get_by_username(name) is not None:
            return False
        await self.admins.add(
            PlatformAdminAccount(new_id(), name, await self.hasher.hash(password))
        )
        return True

    async def login(self, username: str, password: str, ip: str | None = None) -> PlatformSession:
        name = normalise_username(username)
        now = self.clock.now()
        key = PLATFORM_THROTTLE_PREFIX + name
        ip_key = None if ip is None else PLATFORM_THROTTLE_PREFIX + ip
        if await self.throttle.blocked(key, ip_key, now, platform_throttle_limits()):
            raise PlatformTooManyAttempts()
        admin = await self.admins.get_by_username(name)
        if admin is None:
            await self.hasher.hash(password)
            verified = False
        else:
            verified = await self.hasher.verify(admin.password_hash, password) and admin.active
        if admin is None or not verified:
            await self.throttle.record_failure(key, ip_key, now)
            raise PlatformBadCredentials()
        await self.throttle.reset(key)
        expires_at = now + timedelta(hours=PLATFORM_SESSION_HOURS)
        return PlatformSession(admin, self.tokens.issue(admin.id, expires_at), expires_at)

    async def authenticate(self, token: str | None) -> PlatformAdminAccount:
        if not token:
            raise PlatformAuthRequired()
        admin_id = self.tokens.decode(token, self.clock.now())
        admin = await self.admins.get(admin_id) if admin_id else None
        if admin is None or not admin.active:
            raise PlatformAuthRequired()
        return admin

    def check_host(self, raw: str) -> str:
        host = normalise_host(raw)
        if not HOST_PATTERN.fullmatch(host):
            raise ValidationFailed(fields={"host": "invalid"})
        # AI-CONTEXT: a custom domain under the base domain would win over another shop's slug.
        base = normalise_host(self.base_domain)
        reserved = {normalise_host(self.platform_host), base} - {""}
        if host in reserved or (base and host.endswith("." + base)):
            raise ValidationFailed(fields={"host": "reserved"})
        return host

    def default_host(self, slug: str, domains: tuple[ShopDomain, ...]) -> str | None:
        base = normalise_host(self.base_domain)
        if base and base_domain_label(f"{slug}.{base}", base) == slug:
            return f"{slug}.{base}"
        return domains[0].host if domains else None

    async def view(self, record: ShopRecord) -> Shop:
        domains = tuple(await self.shops.domains(record.id))
        owner = await self.shops.owner(record.id)
        since = self.clock.now() - timedelta(days=ORDERS_WINDOW_DAYS)
        return Shop(
            id=record.id,
            slug=record.slug,
            name=record.name,
            active=record.active,
            created_at=record.created_at,
            domains=domains,
            default_host=self.default_host(record.slug, domains),
            owner_username=owner.username if owner else None,
            counts=await self.shops.counts(record.id, since),
        )

    async def load(self, shop_id: str) -> ShopRecord:
        record = await self.shops.get(shop_id)
        if record is None:
            raise ShopNotFound()
        return record

    async def shop(self, shop_id: str) -> Shop:
        return await self.view(await self.load(shop_id))

    async def list_shops(self) -> list[Shop]:
        return [await self.view(record) for record in await self.shops.every()]

    async def record(
        self, admin: PlatformAdminAccount, action: str, shop_id: str, before: dict, after: dict
    ) -> None:
        await self.audit.record(
            f"platform.{action}",
            "store",
            shop_id,
            before or None,
            {**after, "platform_admin": admin.username},
            store_id=shop_id,
            actor_id=None,
        )

    async def create_shop(
        self,
        admin: PlatformAdminAccount,
        slug: str,
        name: str,
        owner_username: str,
        owner_password: str,
        domains: list[str] | None = None,
    ) -> Shop:
        slug = check_slug(slug)
        name = check_name(name)
        username = normalise_username(owner_username)
        if not username or ":" in username:
            raise ValidationFailed(fields={"owner_username": "invalid"})
        check_password_rule(owner_password)
        hosts = list(dict.fromkeys(self.check_host(host) for host in domains or []))
        if await self.shops.slug_exists(slug):
            raise SlugTaken()
        store = Store(id=new_id(), name=name, slug=slug)
        await self.shops.add(store)
        await self.users.add(
            User(
                id=new_id(),
                store_id=store.id,
                username=username,
                password_hash=await self.hasher.hash(owner_password),
                roles=(Role.OWNER,),
            )
        )
        for host in hosts:
            await self.shops.add_domain(store.id, host)
        await self.settings.set("store.name", name, store.id)
        await self.record(
            admin,
            "shop_create",
            store.id,
            {},
            {"slug": slug, "name": name, "owner_username": username, "domains": hosts},
        )
        return await self.shop(store.id)

    async def update_shop(
        self,
        admin: PlatformAdminAccount,
        shop_id: str,
        name: str | None = None,
        active: bool | None = None,
    ) -> Shop:
        record = await self.load(shop_id)
        new_name = record.name if name is None else check_name(name)
        new_active = record.active if active is None else active
        if (new_name, new_active) != (record.name, record.active):
            await self.shops.update(shop_id, new_name, new_active)
            if new_name != record.name:
                await self.settings.set("store.name", new_name, shop_id)
            await self.record(
                admin,
                "shop_update",
                shop_id,
                {"name": record.name, "active": record.active},
                {"name": new_name, "active": new_active},
            )
        return await self.view(replace(record, name=new_name, active=new_active))

    async def add_domain(self, admin: PlatformAdminAccount, shop_id: str, raw_host: str) -> Shop:
        record = await self.load(shop_id)
        host = self.check_host(raw_host)
        await self.shops.add_domain(shop_id, host)
        await self.record(admin, "domain_add", shop_id, {}, {"host": host})
        return await self.view(record)

    async def remove_domain(
        self, admin: PlatformAdminAccount, shop_id: str, domain_id: str
    ) -> Shop:
        record = await self.load(shop_id)
        host = await self.shops.remove_domain(shop_id, domain_id)
        if host is not None:
            await self.record(admin, "domain_remove", shop_id, {"host": host}, {})
        return await self.view(record)

    async def set_owner_password(
        self, admin: PlatformAdminAccount, shop_id: str, password: str
    ) -> None:
        await self.load(shop_id)
        check_password_rule(password)
        owner = await self.shops.owner(shop_id)
        if owner is None:
            raise OwnerMissing()
        now = self.clock.now()
        await self.users.update(
            replace(owner, password_hash=await self.hasher.hash(password), updated_at=now)
        )
        await self.refresh_tokens.revoke_all_for_user(shop_id, owner.id, now)
        await self.record(admin, "owner_password", shop_id, {}, {"owner_username": owner.username})
