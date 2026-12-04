import hashlib
import unicodedata
from urllib.parse import urlsplit

from app.core.delivery.errors import DeliveryTrackingInvalid

YANDEX = "yandex"
TRACKING_HOSTS = "delivery.yandex_tracking_hosts"
URL_MAX = 500
EXTERNAL_ID_MAX = 100
FEE_MAX = 2**53 - 1
TRACKING_JOB = "yandex.tracking"


def allowed_hosts(raw: object) -> list[str]:
    return [h.strip().lower().strip(".") for h in str(raw or "").split(",") if h.strip()]


def valid_tracking_url(url: object, hosts: list[str]) -> str:
    if not isinstance(url, str):
        raise DeliveryTrackingInvalid(fields={"tracking_url": "invalid"})
    text = url.strip()
    if (
        not text
        or len(text) > URL_MAX
        or any(c.isspace() or unicodedata.category(c)[0] == "C" for c in url)
    ):
        raise DeliveryTrackingInvalid(fields={"tracking_url": "invalid"})
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as error:
        raise DeliveryTrackingInvalid(fields={"tracking_url": "invalid"}) from error
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
        raise DeliveryTrackingInvalid(fields={"tracking_url": "invalid"})
    if not any(host == h or host.endswith("." + h) for h in hosts):
        raise DeliveryTrackingInvalid(fields={"tracking_url": "host"})
    return text


def clean_external_id(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if len(text) > EXTERNAL_ID_MAX:
        raise DeliveryTrackingInvalid(fields={"external_id": "length"})
    return text or None


def valid_fee(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= FEE_MAX:
        raise DeliveryTrackingInvalid(fields={"fee": "invalid"})
    return value


def tracking_dedupe(delivery_id: str, url: str) -> str:
    digest = hashlib.sha256(url.encode()).hexdigest()[:16]
    return f"{TRACKING_JOB}:{delivery_id}:{digest}"
