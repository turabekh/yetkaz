import traceback
from dataclasses import dataclass
from typing import Any

import pytest
from aiohttp import ClientError

from app.core.messaging.ports import FileTooLarge, FileUnavailable
from app.infra.telegram.messenger import TelegramMessenger

TOKEN_URL = "https://api.telegram.org/file/bot123456:SECRET/voice/file_1.oga"


@dataclass
class FoundFile:
    file_size: int | None
    file_path: str | None = "voice/file_1.oga"


class StubBot:
    def __init__(
        self,
        chunks: list[bytes],
        file_size: int | None = None,
        get_error: Exception | None = None,
        download_error: Exception | None = None,
    ) -> None:
        self.chunks = chunks
        self.file_size = file_size
        self.get_error = get_error
        self.download_error = download_error
        self.written = 0

    async def get_file(self, file_id: str) -> FoundFile:
        if self.get_error is not None:
            raise self.get_error
        return FoundFile(self.file_size)

    async def download_file(self, file_path: str, destination: Any) -> Any:
        for chunk in self.chunks:
            destination.write(chunk)
            self.written += len(chunk)
        if self.download_error is not None:
            raise self.download_error
        return destination


def leaks_token(failure: BaseException) -> bool:
    formatted = "".join(traceback.format_exception(failure))
    cause = failure.__cause__ or failure.__context__ if not failure.__suppress_context__ else None
    return "SECRET" in str(failure) or "SECRET" in formatted or "SECRET" in str(cause or "")


async def test_download_streams_the_chunks_into_bytes() -> None:
    bot = StubBot([b"Ogg", b"S-audio"], file_size=10)
    assert await TelegramMessenger(bot).download("f1", 100) == b"OggS-audio"


async def test_download_without_a_file_size_stops_once_the_limit_is_passed() -> None:
    bot = StubBot([b"x" * 60, b"x" * 60, b"x" * 60], file_size=None)
    with pytest.raises(FileTooLarge):
        await TelegramMessenger(bot).download("f1", 100)
    assert bot.written == 60


async def test_download_with_a_declared_size_over_the_limit_is_refused_before_streaming() -> None:
    bot = StubBot([b"x"], file_size=101)
    with pytest.raises(FileTooLarge):
        await TelegramMessenger(bot).download("f1", 100)
    assert bot.written == 0


@pytest.mark.parametrize("stage", ["get_file", "download"])
async def test_download_errors_never_carry_the_bot_token_url(stage: str) -> None:
    error = ClientError(f"Cannot connect to {TOKEN_URL}")
    bot = (
        StubBot([], get_error=error)
        if stage == "get_file"
        else StubBot([b"x"], file_size=1, download_error=error)
    )
    with pytest.raises(FileUnavailable) as raised:
        await TelegramMessenger(bot).download("f1", 100)
    assert raised.value.__cause__ is None
    assert not leaks_token(raised.value)


async def test_oversized_stream_error_does_not_carry_the_bot_token_url() -> None:
    bot = StubBot([b"x" * 200], file_size=None)
    with pytest.raises(FileTooLarge) as raised:
        await TelegramMessenger(bot).download("f1", 100)
    assert raised.value.__cause__ is None
    assert not leaks_token(raised.value)
