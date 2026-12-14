import secrets
from urllib.parse import quote, urlsplit, urlunsplit

from app.core.settings.entities import is_https_url

LINK_ENABLED = "delivery.link_enabled"
LINK_HOURS = "delivery.link_hours"


def new_link_token() -> str:
    return secrets.token_urlsafe(32)


def link_url(base: str, token: str) -> str:
    relative = f"/d/{quote(token, safe='')}"
    if not base or not is_https_url(base):
        return relative
    parts = urlsplit(base)
    if parts.query or parts.fragment or "?" in base or "#" in base:
        return relative
    path = f"{parts.path.rstrip('/')}/d/{quote(token, safe='')}"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))
