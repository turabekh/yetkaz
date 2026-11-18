from datetime import UTC, datetime
from itertools import count

from aiogram.types import CallbackQuery, Chat, Contact, Location, Message, Update, User, Voice

_ids = count(1)
NOW = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)


def user(telegram_id: int, first_name: str = "Ali") -> User:
    return User(id=telegram_id, is_bot=False, first_name=first_name)


def message(
    telegram_id: int, text: str | None = None, voice: bool = False, chat_type: str = "private"
) -> Message:
    return Message(
        message_id=next(_ids),
        date=NOW,
        chat=Chat(id=telegram_id, type=chat_type),
        from_user=user(telegram_id),
        text=text,
        voice=Voice(file_id="v1", file_unique_id="u1", duration=3) if voice else None,
    )


def text_update(telegram_id: int, text: str, chat_type: str = "private") -> Update:
    return Update(update_id=next(_ids), message=message(telegram_id, text, chat_type=chat_type))


def voice_update(telegram_id: int) -> Update:
    return Update(update_id=next(_ids), message=message(telegram_id, voice=True))


def callback_update(telegram_id: int, data: str, message_id: int = 500) -> Update:
    origin = Message(
        message_id=message_id,
        date=NOW,
        chat=Chat(id=telegram_id, type="private"),
        from_user=User(id=1, is_bot=True, first_name="Bot"),
        text="Tilni tanlang",
    )
    return Update(
        update_id=next(_ids),
        callback_query=CallbackQuery(
            id=str(next(_ids)),
            from_user=user(telegram_id),
            chat_instance="ci",
            data=data,
            message=origin,
        ),
    )


def location_update(
    telegram_id: int, lat: float = 40.7821, lng: float = 72.3442, chat_type: str = "private"
) -> Update:
    base = message(telegram_id, chat_type=chat_type)
    located = base.model_copy(update={"location": Location(latitude=lat, longitude=lng)})
    return Update(update_id=next(_ids), message=located)


def contact_update(telegram_id: int, phone: str, owner_id: int | None) -> Update:
    base = message(telegram_id)
    shared = Contact(phone_number=phone, first_name="Ali", user_id=owner_id)
    return Update(update_id=next(_ids), message=base.model_copy(update={"contact": shared}))
