from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from string import Formatter

import pytest
from aiogram import Bot
from aiogram.types import Audio, Update, VideoNote, Voice

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.clock import FixedClock
from app.core.messaging.fakes import FakeMessenger
from app.core.telegram.entities import TelegramChat
from app.core.telegram.fakes import (
    InMemoryCallbackRepo,
    InMemoryTelegramChatRepo,
    InMemoryTelegramUsers,
)
from app.core.telegram.service import CallbackService, TelegramChatService
from app.core.voice.entities import (
    IntakeResult,
    TelegramSender,
    VoiceMessage,
    VoiceRequest,
    VoiceStatus,
)
from app.core.voice.errors import (
    VoiceAccountInactive,
    VoiceOrdersOff,
    VoiceTooLarge,
    VoiceTooLong,
    VoiceTooMany,
)
from app.infra.bot import bot_services
from tests.bot.builders import NOW, message

STORE = "store-1"
ALI = 3011
VOICE_KEYS = (
    "voice_ack",
    "voice_too_long",
    "voice_too_large",
    "voice_only",
    "voice_account_inactive",
    "voice_too_many",
    "voice_orders_off",
)


@dataclass
class FakeIntake:
    locale: str = "uz"
    max_seconds: int = 120
    max_bytes: int = 5 * 1024 * 1024
    inactive: bool = False
    too_many: bool = False
    follow_up: bool = False
    orders_off: bool = False
    requests: dict[tuple[int, int], VoiceRequest] = field(default_factory=dict)
    calls: list[tuple[TelegramSender, VoiceMessage, str | None]] = field(default_factory=list)

    async def receive(
        self, sender: TelegramSender, voice: VoiceMessage, chat_locale: str | None = None
    ) -> IntakeResult:
        self.calls.append((sender, voice, chat_locale))
        if self.orders_off:
            raise VoiceOrdersOff()
        key = (voice.chat_id, voice.message_id)
        if key in self.requests:
            return IntakeResult(self.requests[key], False, self.locale)
        if self.too_many:
            raise VoiceTooMany(fields={"max_per_hour": "20"})
        if voice.duration_seconds > self.max_seconds:
            raise VoiceTooLong(fields={"max_seconds": str(self.max_seconds)})
        if voice.size_bytes is not None and voice.size_bytes > self.max_bytes:
            raise VoiceTooLarge(fields={"max_bytes": str(self.max_bytes)})
        if self.inactive:
            raise VoiceAccountInactive()
        request = VoiceRequest(
            f"vr-{len(self.requests) + 1}",
            STORE,
            "user-ali",
            voice.chat_id,
            voice.message_id,
            voice.file_id,
            voice.file_unique_id,
            voice.duration_seconds,
            VoiceStatus.RECEIVED,
            NOW,
            NOW,
        )
        self.requests[key] = request
        return IntakeResult(request, True, self.locale, self.follow_up)


class Harness:
    def __init__(self, with_voice: bool = True) -> None:
        self.clock = FixedClock(NOW)
        self.chats = InMemoryTelegramChatRepo()
        self.intake = FakeIntake()
        self.messenger = FakeMessenger()
        self.shop_url = ""
        scope = self.voice_scope if with_voice else None
        self.dispatcher = build_dispatcher(
            BotServices(self.chat_scope, self.messenger, voice=scope)
        )
        self.bot = Bot("123456:TEST")

    async def webapp_url(self) -> str:
        return self.shop_url

    @asynccontextmanager
    async def chat_scope(self) -> AsyncIterator[TelegramChatService]:
        callbacks = CallbackService(InMemoryCallbackRepo(), self.clock, STORE)
        yield TelegramChatService(
            self.chats, InMemoryTelegramUsers(), callbacks, self.clock, STORE, self.webapp_url
        )

    @asynccontextmanager
    async def voice_scope(self) -> AsyncIterator[FakeIntake]:
        yield self.intake

    def set_locale(self, locale: str) -> None:
        self.chats.rows[(STORE, ALI)] = TelegramChat(STORE, ALI, locale, NOW, NOW)

    async def feed(self, update: Update) -> None:
        await self.dispatcher.feed_update(self.bot, update)

    def texts(self) -> list[str]:
        return [sent.text for sent in self.messenger.sent()]


def voice_update(
    unique: str = "u1",
    duration: int = 7,
    size: int | None = 30_000,
    chat_type: str = "private",
    language_code: str | None = None,
    message_id: int | None = None,
) -> Update:
    base = message(ALI, chat_type=chat_type)
    if message_id is not None:
        base = base.model_copy(update={"message_id": message_id})
    voice = Voice(
        file_id=f"file-{unique}",
        file_unique_id=unique,
        duration=duration,
        mime_type="audio/ogg",
        file_size=size,
    )
    author = base.from_user.model_copy(update={"language_code": language_code})
    return Update(
        update_id=base.message_id,
        message=base.model_copy(update={"voice": voice, "from_user": author}),
    )


def media_update(kind: str) -> Update:
    base = message(ALI)
    media = {
        "video_note": VideoNote(file_id="vn", file_unique_id="vn1", length=240, duration=4),
        "audio": Audio(file_id="au", file_unique_id="au1", duration=30),
    }[kind]
    return Update(update_id=base.message_id, message=base.model_copy(update={kind: media}))


@pytest.fixture
def harness() -> Harness:
    return Harness()


def test_voice_texts_exist_in_both_locales_with_the_same_fields() -> None:
    for key in VOICE_KEYS:
        fields = [
            {name for _, name, _, _ in Formatter().parse(CATALOGUES[locale][key]) if name}
            for locale in ("uz", "ru")
        ]
        assert fields[0] == fields[1], key
        assert CATALOGUES["uz"][key] != CATALOGUES["ru"][key]


def test_acknowledgement_wording_matches_the_design() -> None:
    assert CATALOGUES["uz"]["voice_ack"] == "Eshitdim, bir daqiqa…"
    assert CATALOGUES["ru"]["voice_ack"] == "Слышу, минуту…"


async def test_voice_is_received_and_acknowledged(harness: Harness) -> None:
    await harness.feed(voice_update(duration=9, size=12_345))
    sender, voice, _ = harness.intake.calls[0]
    assert sender == TelegramSender(ALI, "Ali", None)
    assert voice.chat_id == ALI
    assert (voice.file_id, voice.file_unique_id, voice.duration_seconds) == ("file-u1", "u1", 9)
    assert (voice.mime_type, voice.size_bytes) == ("audio/ogg", 12_345)
    assert harness.texts() == [CATALOGUES["uz"]["voice_ack"]]
    assert harness.messenger.sent()[0].chat_id == ALI


@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_acknowledgement_uses_the_customer_locale(harness: Harness, locale: str) -> None:
    harness.intake.locale = locale
    await harness.feed(voice_update())
    assert harness.texts() == [CATALOGUES[locale]["voice_ack"]]


async def test_duplicate_delivery_gets_a_reply_each_time_but_one_request(harness: Harness) -> None:
    await harness.feed(voice_update("same", message_id=77))
    await harness.feed(voice_update("same", message_id=77))
    assert len(harness.intake.requests) == 1
    assert harness.texts() == [CATALOGUES["uz"]["voice_ack"]] * 2


@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_too_long_voice_gets_a_polite_refusal_with_the_limit(
    harness: Harness, locale: str
) -> None:
    harness.set_locale(locale)
    harness.intake.max_seconds = 90
    await harness.feed(voice_update(duration=91))
    assert harness.texts() == [CATALOGUES[locale]["voice_too_long"].format(max="90")]
    assert "90" in harness.texts()[0]
    assert harness.intake.requests == {}


async def test_default_refusal_names_two_minutes_in_seconds(harness: Harness) -> None:
    await harness.feed(voice_update(duration=121))
    assert harness.texts() == ["Iltimos, qisqaroq ovozli xabar yuboring (120 soniyagacha)."]


@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_too_large_voice_gets_a_polite_refusal_in_megabytes(
    harness: Harness, locale: str
) -> None:
    harness.set_locale(locale)
    await harness.feed(voice_update(size=6 * 1024 * 1024))
    assert harness.texts() == [CATALOGUES[locale]["voice_too_large"].format(max="5")]
    assert harness.intake.requests == {}


async def test_refusal_falls_back_to_the_telegram_language(harness: Harness) -> None:
    await harness.feed(voice_update(duration=500, language_code="ru"))
    assert harness.texts() == [CATALOGUES["ru"]["voice_too_long"].format(max="120")]


async def test_inactive_account_is_told_to_contact_the_shop(harness: Harness) -> None:
    harness.intake.inactive = True
    await harness.feed(voice_update())
    assert harness.texts() == [CATALOGUES["uz"]["voice_account_inactive"]]


@pytest.mark.parametrize("kind", ["video_note", "audio"])
@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_video_notes_and_audio_files_ask_for_a_voice_message(
    harness: Harness, kind: str, locale: str
) -> None:
    harness.set_locale(locale)
    await harness.feed(media_update(kind))
    assert harness.texts() == [CATALOGUES[locale]["voice_only"]]
    assert harness.intake.calls == []


async def test_voice_in_a_group_is_ignored(harness: Harness) -> None:
    await harness.feed(voice_update(chat_type="group"))
    assert harness.intake.calls == []
    assert harness.messenger.outbox == []


async def test_without_the_intake_wired_the_placeholder_remains() -> None:
    harness = Harness(with_voice=False)
    await harness.feed(voice_update())
    assert harness.texts() == [CATALOGUES["uz"]["voice_soon"]]


def test_production_services_wire_voice_intake() -> None:
    services = bot_services(
        object(), FakeMessenger(), FixedClock(NOW + timedelta(0)), store_id="s1"
    )
    assert services.voice is not None


@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_too_many_voices_get_a_polite_wait_message(harness: Harness, locale: str) -> None:
    harness.set_locale(locale)
    harness.intake.too_many = True
    await harness.feed(voice_update())
    assert harness.texts() == [CATALOGUES[locale]["voice_too_many"]]
    assert harness.intake.requests == {}


async def test_the_chat_locale_is_passed_to_the_intake(harness: Harness) -> None:
    harness.set_locale("ru")
    await harness.feed(voice_update(language_code="uz"))
    assert harness.intake.calls[0][2] == "ru"


async def test_refusal_maps_regional_russian_codes_to_russian(harness: Harness) -> None:
    await harness.feed(voice_update(duration=500, language_code="ru-RU"))
    assert harness.texts() == [CATALOGUES["ru"]["voice_too_long"].format(max="120")]


@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_voice_while_a_proposal_is_open_gets_the_follow_up_ack(
    harness: Harness, locale: str
) -> None:
    harness.intake.follow_up = True
    harness.intake.locale = locale
    await harness.feed(voice_update(duration=4, size=1_000))
    assert harness.texts() == [CATALOGUES[locale]["voice_ack_follow_up"]]
    assert CATALOGUES["uz"]["voice_ack_follow_up"] == "Qo\u2018shib qo\u2018yaman…"


def test_voice_orders_off_wording_matches_the_owner_text() -> None:
    assert CATALOGUES["uz"]["voice_orders_off"] == (
        "Hozircha ovozli buyurtma ishlamayapti. Iltimos, mahsulotlarni do\u2018kondan tanlang."
    )
    assert CATALOGUES["ru"]["voice_orders_off"] == (
        "Голосовые заказы пока не работают. Пожалуйста, выберите товары в магазине."
    )


@pytest.mark.parametrize("locale", ["uz", "ru"])
async def test_voice_while_voice_orders_are_off_gets_the_note_and_no_request(
    harness: Harness, locale: str
) -> None:
    harness.set_locale(locale)
    harness.intake.orders_off = True
    await harness.feed(voice_update())
    assert harness.texts() == [CATALOGUES[locale]["voice_orders_off"]]
    assert harness.intake.requests == {}


async def test_voice_orders_off_note_falls_back_to_the_telegram_language(
    harness: Harness,
) -> None:
    harness.intake.orders_off = True
    await harness.feed(voice_update(language_code="ru"))
    assert harness.texts() == [CATALOGUES["ru"]["voice_orders_off"]]


async def test_voice_orders_off_note_carries_the_open_shop_button(harness: Harness) -> None:
    harness.shop_url = "https://shop.example/app"
    harness.intake.orders_off = True
    await harness.feed(voice_update())
    keyboard = harness.messenger.sent()[0].keyboard
    assert keyboard is not None
    shop = keyboard.rows[0][0]
    assert shop.text == CATALOGUES["uz"]["menu_shop"]
    assert shop.webapp_url == "https://shop.example/app"


async def test_voice_orders_off_note_has_no_shop_button_without_a_shop_url(
    harness: Harness,
) -> None:
    harness.intake.orders_off = True
    await harness.feed(voice_update())
    keyboard = harness.messenger.sent()[0].keyboard
    assert keyboard is not None
    assert all(button.webapp_url is None for row in keyboard.rows for button in row)
