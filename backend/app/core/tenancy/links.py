from typing import Protocol

from app.core.tenancy.resolver import normalise_host


class ShopHosts(Protocol):
    async def slug_of(self, store_id: str) -> str | None: ...

    async def first_host(self, store_id: str) -> str | None: ...


async def default_host(hosts: ShopHosts, base_domain: str, store_id: str) -> str | None:
    base = normalise_host(base_domain)
    slug = await hosts.slug_of(store_id) if base else None
    if base and slug:
        return f"{slug}.{base}"
    return await hosts.first_host(store_id)


async def default_webapp_url(hosts: ShopHosts, base_domain: str, store_id: str) -> str:
    host = await default_host(hosts, base_domain, store_id)
    return f"https://{host}/" if host else ""
