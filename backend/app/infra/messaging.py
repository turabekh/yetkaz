from aiogram import Bot
from aiogram.utils.token import TokenValidationError, validate_token

from app.core.messaging.fakes import FakeMessenger
from app.core.messaging.ports import Messenger
from app.infra.environment import ProcessEnvironment
from app.infra.telegram.messenger import TelegramMessenger

TOKEN_MISSING = "missing"
TOKEN_MALFORMED = "malformed"
TOKEN_USABLE = "usable"


def usable_token(token: str) -> bool:
    try:
        return validate_token(token.strip())
    except TokenValidationError:
        return False


def raw_bot_token() -> str:
    return (ProcessEnvironment().read("TELEGRAM_BOT_TOKEN") or "").strip()


def token_state(token: str) -> str:
    if not token.strip():
        return TOKEN_MISSING
    return TOKEN_USABLE if usable_token(token) else TOKEN_MALFORMED


def bot_token() -> str:
    token = raw_bot_token()
    return token if usable_token(token) else ""


def build_messenger(token: str | None = None) -> Messenger:
    token = bot_token() if token is None else token
    if not usable_token(token):
        return FakeMessenger()
    return TelegramMessenger(Bot(token))


async def close_messenger(messenger: Messenger) -> None:
    if isinstance(messenger, TelegramMessenger):
        await messenger.bot.session.close()
