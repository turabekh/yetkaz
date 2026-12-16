import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from app.core.accounts.entities import Store
from app.core.tenancy.errors import UnknownHost

DEFAULT_TENANT_CACHE_SECONDS = 30.0
HOST_MAX = 253


class TenantStores(Protocol):
    async def by_host(self, host: str) -> Store | None: ...

    async def get_by_slug(self, slug: str) -> Store | None: ...


def normalise_host(raw: str | None) -> str:
    host = (raw or "").strip().lower()
    bracketed = host.startswith("[")
    host = host.partition("]")[0] + "]" if bracketed else host.partition(":")[0]
    return host.rstrip(".")[:HOST_MAX]


def base_domain_label(host: str, base_domain: str) -> str | None:
    base = normalise_host(base_domain)
    if not base or not host.endswith("." + base):
        return None
    label = host[: -len(base) - 1]
    return label if label and "." not in label else None


@dataclass
class TenantCache:
    ttl: float = DEFAULT_TENANT_CACHE_SECONDS
    monotonic: Callable[[], float] = time.monotonic
    entries: dict[str, tuple[float, str | None]] = field(default_factory=dict)

    def get(self, host: str) -> tuple[bool, str | None]:
        entry = self.entries.get(host)
        if entry is None or entry[0] <= self.monotonic():
            self.entries.pop(host, None)
            return False, None
        return True, entry[1]

    def put(self, host: str, store_id: str | None) -> None:
        if self.ttl > 0:
            self.entries[host] = (self.monotonic() + self.ttl, store_id)

    def clear(self) -> None:
        self.entries.clear()


@dataclass
class TenantResolver:
    stores: TenantStores
    base_domain: str = ""
    fallback_slug: str = "main"
    cache: TenantCache | None = None
    platform_host: str = ""

    async def store_id(self, raw_host: str | None) -> str:
        host = normalise_host(raw_host)
        if self.cache is not None:
            hit, cached = self.cache.get(host)
            if hit:
                if cached is None:
                    raise UnknownHost()
                return cached
        store = await self.find(host)
        found = store.id if store is not None and store.active else None
        if self.cache is not None:
            self.cache.put(host, found)
        if found is None:
            raise UnknownHost()
        return found

    async def find(self, host: str) -> Store | None:
        if host and host == normalise_host(self.platform_host):
            return None
        store = await self.stores.by_host(host) if host else None
        if store is not None:
            return store
        base = normalise_host(self.base_domain)
        if base and host == "www." + base:
            store = await self.stores.by_host(base)
            if store is not None:
                return store
        elif base and host.endswith("." + base):
            label = base_domain_label(host, base)
            return await self.stores.get_by_slug(label) if label is not None else None
        if self.fallback_slug:
            return await self.stores.get_by_slug(self.fallback_slug)
        return None
