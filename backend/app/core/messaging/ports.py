from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Button:
    text: str
    callback: str | None = None
    webapp_url: str | None = None
    request_location: bool = False
    request_contact: bool = False


@dataclass(frozen=True)
class Keyboard:
    rows: tuple[tuple[Button, ...], ...]
    inline: bool = False


class Messenger(Protocol):
    async def send(
        self, chat_id: int, text: str, keyboard: Keyboard | None = None
    ) -> int | None: ...

    async def edit(
        self, chat_id: int, message_id: int, text: str, keyboard: Keyboard | None = None
    ) -> None: ...

    async def answer_callback(self, callback_id: str, text: str | None = None) -> None: ...

    async def send_location(self, chat_id: int, lat: float, lng: float) -> int | None: ...


class RecipientUnreachable(Exception):
    pass


class MessageRejected(Exception):
    pass
