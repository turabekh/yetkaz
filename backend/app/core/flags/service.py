from dataclasses import dataclass, field

from app.core.accounts.ports import StoreRepo
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.flags.entities import FlagDef, FlagValue, FlagView
from app.core.flags.errors import UnknownFlag
from app.core.flags.ports import FlagRepo
from app.core.flags.registry import REGISTRY
from app.core.tenancy.context import forbid_default_store

PUBLIC_STORE_SLUG = "main"


@dataclass
class FlagsService:
    repo: FlagRepo
    stores: StoreRepo
    clock: Clock
    audit: AuditService
    registry: dict[str, FlagDef] = field(default_factory=lambda: REGISTRY)
    cache: dict[str, dict[str, FlagValue]] = field(default_factory=dict)

    def definition(self, key: str) -> FlagDef:
        definition = self.registry.get(key)
        if definition is None:
            raise UnknownFlag(key)
        return definition

    def store(self, store_id: str | None) -> str:
        store = store_id or self.audit.context.store_id
        if store is None:
            raise ValueError("flags need a store_id")
        return store

    async def overrides(self, store_id: str) -> dict[str, FlagValue]:
        if store_id not in self.cache:
            self.cache[store_id] = await self.repo.all(store_id)
        return self.cache[store_id]

    # AI-CONTEXT: keys must be string literals at call sites; a static scan checks them.
    async def is_on(self, key: str, store_id: str | None = None) -> bool:
        definition = self.definition(key)
        override = (await self.overrides(self.store(store_id))).get(key)
        return definition.default if override is None else override.enabled

    def view(self, definition: FlagDef, override: FlagValue | None) -> FlagView:
        if override is None:
            return FlagView(definition, definition.default, False)
        return FlagView(
            definition,
            override.enabled,
            True,
            override.updated_by,
            override.updated_by_username,
            override.updated_at,
        )

    async def list(self, store_id: str | None = None) -> list[FlagView]:
        overrides = await self.overrides(self.store(store_id))
        return [self.view(d, overrides.get(d.key)) for d in self.registry.values()]

    async def one(self, key: str, store_id: str | None = None) -> FlagView:
        definition = self.definition(key)
        overrides = await self.overrides(self.store(store_id))
        return self.view(definition, overrides.get(key))

    def defaults(self) -> dict[str, bool]:
        return {d.key: d.default for d in self.registry.values()}

    async def public(
        self, store_slug: str = PUBLIC_STORE_SLUG, store_id: str | None = None
    ) -> dict[str, bool]:
        if store_id is not None:
            return {view.definition.key: view.enabled for view in await self.list(store_id)}
        forbid_default_store("FlagsService.public")
        store = await self.stores.get_by_slug(store_slug)
        if store is None:
            return {d.key: d.default for d in self.registry.values()}
        return {view.definition.key: view.enabled for view in await self.list(store.id)}

    async def set(self, key: str, enabled: bool, store_id: str | None = None) -> bool:
        self.definition(key)
        store = self.store(store_id)
        before = await self.is_on(key, store)
        await self.repo.upsert(
            FlagValue(
                store_id=store,
                key=key,
                enabled=enabled,
                updated_by=self.audit.context.actor_id,
                updated_at=self.clock.now(),
            )
        )
        self.cache.pop(store, None)
        await self.audit.record(
            "flags.update",
            "flag",
            key,
            {"key": key, "enabled": before},
            {"key": key, "enabled": enabled},
            store_id=store,
        )
        return enabled

    async def reset(self, key: str, store_id: str | None = None) -> bool:
        definition = self.definition(key)
        store = self.store(store_id)
        if key not in await self.overrides(store):
            return definition.default
        before = await self.is_on(key, store)
        await self.repo.delete(store, key)
        self.cache.pop(store, None)
        await self.audit.record(
            "flags.reset",
            "flag",
            key,
            {"key": key, "enabled": before},
            {"key": key, "enabled": definition.default},
            store_id=store,
        )
        return definition.default
