from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass

from app.core.messaging.ports import Messenger
from app.core.telegram.service import TelegramChatService

ChatServiceScope = Callable[[], AbstractAsyncContextManager[TelegramChatService]]


@dataclass(frozen=True)
class BotServices:
    chats: ChatServiceScope
    messenger: Messenger
