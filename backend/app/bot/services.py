from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass

from app.core.accounts.address_drafts import AddressDraftService
from app.core.accounts.telegram_link import TelegramLinkService
from app.core.messaging.ports import Messenger
from app.core.telegram.service import TelegramChatService

ChatServiceScope = Callable[[], AbstractAsyncContextManager[TelegramChatService]]
LinkServiceScope = Callable[[], AbstractAsyncContextManager[TelegramLinkService]]
AddressDraftScope = Callable[[], AbstractAsyncContextManager[AddressDraftService]]


@dataclass(frozen=True)
class BotServices:
    chats: ChatServiceScope
    messenger: Messenger
    links: LinkServiceScope | None = None
    addresses: AddressDraftScope | None = None
