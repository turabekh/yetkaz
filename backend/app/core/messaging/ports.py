from typing import Protocol


class Messenger(Protocol):
    async def send(self, chat_id: int, text: str) -> None: ...
