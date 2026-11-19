import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage

from app.core.messaging.ports import MessageRejected, RecipientUnreachable
from app.infra.telegram.messenger import TelegramMessenger

METHOD = SendMessage(chat_id=1, text="x")


class FailingBot:
    def __init__(self, failure: Exception) -> None:
        self.failure = failure

    async def send_message(self, *args, **kwargs) -> None:
        raise self.failure


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            TelegramForbiddenError(METHOD, "Forbidden: bot was blocked by the user"),
            RecipientUnreachable,
        ),
        (TelegramBadRequest(METHOD, "Bad Request: chat not found"), RecipientUnreachable),
        (TelegramBadRequest(METHOD, "Bad Request: message is too long"), MessageRejected),
    ],
)
async def test_telegram_send_errors_map_to_unreachable_or_rejected(failure, expected) -> None:
    messenger = TelegramMessenger(FailingBot(failure))
    with pytest.raises(expected):
        await messenger.send(1, "x")


async def test_other_telegram_errors_propagate_for_retry() -> None:
    messenger = TelegramMessenger(FailingBot(ConnectionError("network down")))
    with pytest.raises(ConnectionError):
        await messenger.send(1, "x")
