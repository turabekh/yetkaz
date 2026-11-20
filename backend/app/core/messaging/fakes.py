from dataclasses import dataclass

from app.core.messaging.ports import FileTooLarge, FileUnavailable, Keyboard


@dataclass(frozen=True)
class SentMessage:
    chat_id: int
    text: str
    keyboard: Keyboard | None = None


@dataclass(frozen=True)
class EditedMessage:
    chat_id: int
    message_id: int
    text: str
    keyboard: Keyboard | None = None


@dataclass(frozen=True)
class SentLocation:
    chat_id: int
    lat: float
    lng: float


@dataclass(frozen=True)
class CallbackAnswer:
    callback_id: str
    text: str | None = None


class FakeMessenger:
    def __init__(self) -> None:
        self.outbox: list[SentMessage | EditedMessage | CallbackAnswer | SentLocation] = []
        self.fail_with: Exception | None = None
        self.location_fail_with: Exception | None = None
        self.files: dict[str, bytes] = {}
        self.download_errors: list[Exception] = []
        self.downloads: list[str] = []

    async def send(self, chat_id: int, text: str, keyboard: Keyboard | None = None) -> int:
        if self.fail_with is not None:
            raise self.fail_with
        self.outbox.append(SentMessage(chat_id, text, keyboard))
        return 1000 + len(self.outbox)

    async def edit(
        self, chat_id: int, message_id: int, text: str, keyboard: Keyboard | None = None
    ) -> None:
        self.outbox.append(EditedMessage(chat_id, message_id, text, keyboard))

    async def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        self.outbox.append(CallbackAnswer(callback_id, text))

    async def send_location(self, chat_id: int, lat: float, lng: float) -> int:
        if self.location_fail_with is not None:
            raise self.location_fail_with
        if self.fail_with is not None:
            raise self.fail_with
        self.outbox.append(SentLocation(chat_id, lat, lng))
        return 1000 + len(self.outbox)

    async def download(self, file_id: str, max_bytes: int | None = None) -> bytes:
        self.downloads.append(file_id)
        if self.download_errors:
            raise self.download_errors.pop(0)
        if file_id not in self.files:
            raise FileUnavailable(file_id)
        data = self.files[file_id]
        if max_bytes is not None and len(data) > max_bytes:
            raise FileTooLarge(file_id)
        return data

    def sent(self) -> list[SentMessage]:
        return [item for item in self.outbox if isinstance(item, SentMessage)]
