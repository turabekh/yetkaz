from decimal import Decimal

import httpx
import pytest

from app.core.voice.proposals import ProposalView, ViewLine
from app.core.voice.readback import (
    TtsUnavailable,
    proposal_speech,
    uz_number,
    uz_qty,
)
from app.infra.tts.elevenlabs import ElevenLabsTextToSpeech


@pytest.mark.parametrize(
    ("value", "words"),
    [
        (0, "nol"),
        (7, "yetti"),
        (10, "o'n"),
        (21, "yigirma bir"),
        (100, "bir yuz"),
        (305, "uch yuz besh"),
        (1_000, "bir ming"),
        (38_000, "o'ttiz sakkiz ming"),
        (120_500, "bir yuz yigirma ming besh yuz"),
        (2_000_000, "ikki million"),
        (1_234_567, "bir million ikki yuz o'ttiz to'rt ming besh yuz oltmish yetti"),
    ],
)
def test_uzbek_numbers_are_spelled_out(value, words):
    assert uz_number(value) == words


@pytest.mark.parametrize(
    ("qty", "words"),
    [("2", "ikki"), ("0.5", "yarim"), ("1.5", "bir yarim"), ("0.300", "0,3"), ("2.000", "ikki")],
)
def test_uzbek_quantities_say_halves_and_keep_other_fractions_as_digits(qty, words):
    assert uz_qty(Decimal(qty)) == words


def line(status, name=None, qty=None, unit=None, phrase="", qty_text=None):
    return ViewLine("l", phrase, status, "p" if name else None, name, qty, qty_text, unit, None)


def view(lines, locale="uz", total=38_000, can_confirm=True, unresolved=0, subtotal=28_000):
    return ProposalView(
        proposal_id="p1",
        status="open",
        locale=locale,
        chat_id=None,
        message_id=None,
        lines=tuple(lines),
        subtotal=subtotal,
        delivery_fee=None if total is None else total - subtotal,
        total=total,
        address_needed=total is None,
        outside_zones=False,
        can_confirm=can_confirm,
        unresolved=unresolved,
    )


def test_uzbek_read_back_lists_items_total_and_asks_to_confirm():
    spoken = proposal_speech(
        view(
            [
                line("sure", "Kartoshka", Decimal("2"), "kg"),
                line("sure", "Non", Decimal("1"), "piece"),
                line("sure", "Sut", Decimal("1.5"), "l"),
            ]
        )
    )
    assert spoken == (
        "Buyurtmangiz: ikki kilo Kartoshka, bir dona Non, bir yarim litr Sut. "
        "Jami o'ttiz sakkiz ming so'm. Tasdiqlaysizmi?"
    )


def test_read_back_names_what_was_not_understood_and_does_not_ask_when_it_cannot_confirm():
    spoken = proposal_speech(
        view(
            [line("sure", "Non", Decimal("2"), "piece"), line("unknown", phrase="zzz")],
            total=None,
            can_confirm=False,
            unresolved=1,
        )
    )
    assert "zzz — buni tushunmadim." in spoken
    assert "ekranda tanlang" in spoken
    assert "Mahsulotlar yigirma sakkiz ming so'm." in spoken
    assert "Tasdiqlaysizmi" not in spoken


def test_read_back_is_empty_only_when_nothing_can_be_said_and_russian_uses_its_own_text():
    assert proposal_speech(view([], can_confirm=False)) == ""
    spoken = proposal_speech(
        view([line("sure", "Хлеб", Decimal("2"), "piece", qty_text="2 шт")], locale="ru")
    )
    assert spoken == "Ваш заказ: Хлеб — 2 шт. Итого 38000 сум. Подтверждаете?"


async def test_elevenlabs_adapter_posts_the_text_and_returns_mp3_without_leaking_the_key():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["xi-api-key"]
        seen["body"] = request.content.decode()
        return httpx.Response(200, content=b"ID3audio", headers={"content-type": "audio/mpeg"})

    speaker = ElevenLabsTextToSpeech(
        "secret-key", voice="voice1", model="eleven_v3", transport=httpx.MockTransport(handler)
    )
    audio = await speaker.speak("Salom", "uz")
    assert (audio.data, audio.mime) == (b"ID3audio", "audio/mpeg")
    assert seen["url"].startswith("https://api.elevenlabs.io/v1/text-to-speech/voice1?")
    assert "output_format=mp3_44100_64" in seen["url"]
    assert seen["key"] == "secret-key"
    assert '"model_id":"eleven_v3"' in seen["body"].replace(" ", "")
    assert "secret-key" not in repr(speaker)


@pytest.mark.parametrize("status", [401, 429, 500])
async def test_elevenlabs_adapter_failures_become_unavailable(status):
    speaker = ElevenLabsTextToSpeech(
        "k", voice="v", transport=httpx.MockTransport(lambda request: httpx.Response(status))
    )
    with pytest.raises(TtsUnavailable):
        await speaker.speak("Salom", "uz")


async def test_elevenlabs_adapter_network_error_becomes_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    speaker = ElevenLabsTextToSpeech("k", voice="v", transport=httpx.MockTransport(handler))
    with pytest.raises(TtsUnavailable):
        await speaker.speak("Salom", "uz")
