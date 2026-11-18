import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl

from app.core.accounts.entities import TelegramIdentity
from app.core.accounts.errors import TelegramInitDataInvalid, TelegramNotConfigured

MAX_FUTURE_SKEW = timedelta(minutes=5)
MAX_INIT_DATA_LENGTH = 8192
WEBAPP_KEY = b"WebAppData"


def webapp_secret(bot_token: str) -> bytes:
    return hmac.new(WEBAPP_KEY, bot_token.encode(), hashlib.sha256).digest()


def data_check_string(fields: dict[str, str]) -> str:
    return "\n".join(f"{key}={fields[key]}" for key in sorted(fields))


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    message = data_check_string(fields).encode()
    return hmac.new(webapp_secret(bot_token), message, hashlib.sha256).hexdigest()


def parse_fields(init_data: str) -> dict[str, str]:
    if not init_data or len(init_data) > MAX_INIT_DATA_LENGTH:
        raise TelegramInitDataInvalid()
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise TelegramInitDataInvalid() from exc
    fields: dict[str, str] = {}
    for key, value in pairs:
        if key in fields:
            raise TelegramInitDataInvalid()
        fields[key] = value
    return fields


def parse_identity(raw_user: str | None) -> TelegramIdentity:
    try:
        user = json.loads(raw_user or "")
        telegram_id = user["id"]
    except (ValueError, TypeError, KeyError) as exc:
        raise TelegramInitDataInvalid() from exc
    if not isinstance(telegram_id, int) or isinstance(telegram_id, bool) or telegram_id <= 0:
        raise TelegramInitDataInvalid()

    def text(key: str) -> str:
        value = user.get(key)
        return value if isinstance(value, str) else ""

    return TelegramIdentity(
        telegram_id, text("first_name"), text("last_name"), text("language_code")
    )


def verify_init_data(
    init_data: str, bot_token: str, now: datetime, max_age: timedelta
) -> TelegramIdentity:
    if not bot_token:
        raise TelegramNotConfigured()
    fields = parse_fields(init_data)
    received = fields.pop("hash", "")
    if not received:
        raise TelegramInitDataInvalid()
    if not hmac.compare_digest(
        sign_init_data(fields, bot_token).encode(), received.lower().encode()
    ):
        raise TelegramInitDataInvalid()
    try:
        auth_date = datetime.fromtimestamp(int(fields.get("auth_date", "")), UTC)
    except (ValueError, OverflowError, OSError) as exc:
        raise TelegramInitDataInvalid() from exc
    if auth_date < now - max_age or auth_date > now + MAX_FUTURE_SKEW:
        raise TelegramInitDataInvalid()
    return parse_identity(fields.get("user"))
