from collections.abc import Awaitable, Callable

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


TokenReader = Callable[[str], Awaitable[str]]


class MessengerPool:
    def __init__(
        self, token_of: TokenReader, build: Callable[[str], Messenger] = build_messenger
    ) -> None:
        self.token_of = token_of
        self.build = build
        self.tokens: dict[str, str] = {}
        self.by_token: dict[str, Messenger] = {}

    async def for_store(self, store_id: str) -> Messenger:
        token = (await self.token_of(store_id) or "").strip()
        token = token if usable_token(token) else ""
        previous = self.tokens.get(store_id)
        self.tokens[store_id] = token
        if previous is not None and previous != token and previous not in self.tokens.values():
            await close_messenger(self.by_token.pop(previous))
        if token not in self.by_token:
            self.by_token[token] = self.build(token)
        return self.by_token[token]

    async def close(self) -> None:
        for messenger in self.by_token.values():
            await close_messenger(messenger)
        self.by_token.clear()
        self.tokens.clear()


class FixedMessengers:
    def __init__(self, messenger: Messenger) -> None:
        self.messenger = messenger

    async def for_store(self, store_id: str) -> Messenger:
        return self.messenger

    async def close(self) -> None:
        return None


def as_pool(
    messengers: "Messenger | MessengerPool | FixedMessengers",
) -> "MessengerPool | FixedMessengers":
    if isinstance(messengers, MessengerPool | FixedMessengers):
        return messengers
    return FixedMessengers(messengers)


async def close_messenger(messenger: Messenger) -> None:
    if isinstance(messenger, TelegramMessenger):
        await messenger.bot.session.close()
