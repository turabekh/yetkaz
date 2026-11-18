from app.core.messaging.fakes import FakeMessenger
from app.core.messaging.ports import Messenger


def build_messenger() -> Messenger:
    # AI-CONTEXT: always the fake until F-202 adds the Telegram adapter (TELEGRAM_BOT_TOKEN).
    return FakeMessenger()
