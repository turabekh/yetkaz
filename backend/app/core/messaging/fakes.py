from dataclasses import dataclass


@dataclass(frozen=True)
class SentMessage:
    chat_id: int
    text: str


class FakeMessenger:
    def __init__(self) -> None:
        self.outbox: list[SentMessage] = []

    async def send(self, chat_id: int, text: str) -> None:
        self.outbox.append(SentMessage(chat_id, text))
