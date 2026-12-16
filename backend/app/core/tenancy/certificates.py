import ipaddress
import re
from dataclasses import dataclass

from app.core.tenancy.resolver import HOST_MAX, TenantStores, base_domain_label, normalise_host

HOST_NAME = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?"
)


def certificate_host(raw: str | None) -> str | None:
    host = (raw or "").lower()
    if not host or len(host) > HOST_MAX or not HOST_NAME.fullmatch(host):
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return host
    return None


def site_host(raw: str) -> str:
    address = raw.strip()
    return normalise_host(address.partition("://")[2] or address)


@dataclass
class CertificateHosts:
    stores: TenantStores
    site_address: str = ""
    base_domain: str = ""
    platform_host: str = ""

    def fixed(self) -> set[str]:
        base = normalise_host(self.base_domain)
        names = {site_host(self.site_address), normalise_host(self.platform_host), base}
        if base:
            names.add("www." + base)
        return names - {""}

    async def allowed(self, raw: str | None) -> bool:
        host = certificate_host(raw)
        if host is None:
            return False
        if host in self.fixed():
            return True
        store = await self.stores.by_host(host)
        if store is None:
            label = base_domain_label(host, self.base_domain)
            store = await self.stores.get_by_slug(label) if label is not None else None
        return store is not None and store.active
