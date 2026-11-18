import re
from collections.abc import Iterable
from dataclasses import dataclass, replace

from app.core.accounts.entities import (
    ADMIN_ROLES,
    ROLE_ORDER,
    STAFF_LOCALES,
    STAFF_ROLES,
    Role,
    User,
    is_staff,
)
from app.core.accounts.errors import (
    ForbiddenRole,
    ForbiddenTarget,
    InvalidUsername,
    LastOwner,
    NoRoles,
    SelfChange,
    SessionExpired,
    StaffNotFound,
    UsernameTaken,
)
from app.core.accounts.ports import PasswordHasher, RefreshTokenRepo, UserRepo
from app.core.accounts.service import check_password_rule, normalise_username
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.errors import ValidationFailed
from app.core.ids import new_id

USERNAME_PATTERN = re.compile(r"[a-z0-9._-]{3,32}")


def ordered_roles(roles: Iterable[Role]) -> tuple[Role, ...]:
    wanted = {Role(role) for role in roles}
    if not wanted:
        raise NoRoles()
    if not wanted <= STAFF_ROLES:
        raise ValidationFailed(fields={"roles": "invalid"})
    return tuple(role for role in ROLE_ORDER if role in wanted)


def staff_snapshot(user: User) -> dict:
    return {"username": user.username, "roles": list(user.roles), "active": user.active}


def is_owner(user: User) -> bool:
    return Role.OWNER in user.roles


@dataclass
class StaffService:
    users: UserRepo
    refresh_tokens: RefreshTokenRepo
    hasher: PasswordHasher
    audit: AuditService
    clock: Clock

    async def list(self, store_id: str, actor_id: str) -> list[User]:
        await self.load_actor(store_id, actor_id)
        return [user for user in await self.users.list(store_id) if is_staff(user)]

    async def create(
        self,
        store_id: str,
        actor_id: str,
        username: str,
        password: str,
        roles: Iterable[Role],
        locale: str = "uz",
    ) -> User:
        actor = await self.load_actor(store_id, actor_id)
        name = normalise_username(username)
        if not USERNAME_PATTERN.fullmatch(name):
            raise InvalidUsername()
        wanted = ordered_roles(roles)
        if locale not in STAFF_LOCALES:
            raise ValidationFailed(fields={"locale": "invalid"})
        if Role.OWNER in wanted and not is_owner(actor):
            raise ForbiddenTarget()
        check_password_rule(password)
        if await self.users.get_by_username(store_id, name) is not None:
            raise UsernameTaken()
        now = self.clock.now()
        user = User(
            id=new_id(),
            store_id=store_id,
            username=name,
            password_hash=await self.hasher.hash(password),
            roles=wanted,
            locale=locale,
            created_at=now,
            updated_at=now,
        )
        await self.users.add(user)
        after = {**staff_snapshot(user), "locale": user.locale}
        await self.audit.record("staff.create", "user", user.id, after=after, store_id=store_id)
        return user

    async def set_roles(
        self, store_id: str, actor_id: str, user_id: str, roles: Iterable[Role]
    ) -> User:
        actor = await self.load_actor(store_id, actor_id)
        target = await self.load_target(store_id, user_id)
        wanted = ordered_roles(roles)
        self.check_may_manage(actor, target)
        if Role.OWNER in wanted and not is_owner(actor):
            raise ForbiddenTarget()
        if is_owner(target) and Role.OWNER not in wanted:
            await self.check_not_last_owner(store_id, target)
        if actor.id == target.id and any(r in actor.roles and r not in wanted for r in ADMIN_ROLES):
            raise SelfChange()
        if wanted == target.roles:
            return target
        return await self.save("staff.roles", target, replace(target, roles=wanted))

    async def reset_password(
        self, store_id: str, actor_id: str, user_id: str, password: str
    ) -> User:
        actor = await self.load_actor(store_id, actor_id)
        target = await self.load_target(store_id, user_id)
        self.check_may_manage(actor, target)
        check_password_rule(password)
        changed = replace(target, password_hash=await self.hasher.hash(password))
        saved = await self.save("staff.password_reset", target, changed)
        await self.refresh_tokens.revoke_all_for_user(store_id, target.id, self.clock.now())
        return saved

    async def deactivate(self, store_id: str, actor_id: str, user_id: str) -> User:
        actor = await self.load_actor(store_id, actor_id)
        target = await self.load_target(store_id, user_id)
        self.check_may_manage(actor, target)
        if is_owner(target) and target.active:
            await self.check_not_last_owner(store_id, target)
        if actor.id == target.id:
            raise SelfChange()
        await self.refresh_tokens.revoke_all_for_user(store_id, target.id, self.clock.now())
        if not target.active:
            return target
        return await self.save("staff.deactivate", target, replace(target, active=False))

    async def activate(self, store_id: str, actor_id: str, user_id: str) -> User:
        actor = await self.load_actor(store_id, actor_id)
        target = await self.load_target(store_id, user_id)
        self.check_may_manage(actor, target)
        if target.active:
            return target
        return await self.save("staff.activate", target, replace(target, active=True))

    async def save(self, action: str, before: User, after: User) -> User:
        changed = replace(after, updated_at=self.clock.now())
        await self.users.update(changed)
        await self.audit.record(
            action,
            "user",
            before.id,
            before=staff_snapshot(before),
            after=staff_snapshot(changed),
            store_id=before.store_id,
        )
        return changed

    async def load_actor(self, store_id: str, actor_id: str) -> User:
        actor = await self.users.get(actor_id)
        if actor is None or actor.store_id != store_id or not actor.active:
            raise SessionExpired()
        if not ADMIN_ROLES & set(actor.roles):
            raise ForbiddenRole()
        return actor

    async def load_target(self, store_id: str, user_id: str) -> User:
        target = await self.users.get(user_id)
        if target is None or target.store_id != store_id or not is_staff(target):
            raise StaffNotFound()
        return target

    def check_may_manage(self, actor: User, target: User) -> None:
        if is_owner(target) and not is_owner(actor):
            raise ForbiddenTarget()

    async def check_not_last_owner(self, store_id: str, target: User) -> None:
        owners = await self.users.active_owner_ids(store_id, lock=True)
        others = [owner_id for owner_id in owners if owner_id != target.id]
        if not others:
            raise LastOwner()
