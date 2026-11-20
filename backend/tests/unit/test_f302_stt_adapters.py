import logging
import math

import httpx
import pytest

from app.core.settings.registry import REGISTRY
from app.core.voice.audio import AudioConversionFailed
from app.core.voice.fakes import FakeAudioConverter, FakeSpeechToText
from app.core.voice.stt import SttRejected, SttUnavailable
from app.infra.audio.ffmpeg import FfmpegAudioConverter
from app.infra.stt.aisha import AISHA_URL, AishaSpeechToText
from app.infra.stt.elevenlabs import ELEVENLABS_URL, ElevenLabsSpeechToText, keyterms
from app.infra.voice import stt_selector

KEY = "sk-secret-test-key-0123456789"


class Recorder:
    def __init__(self, status: int = 200, body: object = None, exc: Exception | None = None):
        self.status = status
        self.body = body if body is not None else {}
        self.exc = exc
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.exc is not None:
            raise self.exc
        return httpx.Response(self.status, json=self.body)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def form_fields(request: httpx.Request) -> list[tuple[str, str]]:
    content_type = request.headers["content-type"]
    boundary = content_type.split("boundary=")[1].encode()
    fields: list[tuple[str, str]] = []
    for part in request.content.split(b"--" + boundary):
        if b'name="' not in part:
            continue
        head, _, value = part.partition(b"\r\n\r\n")
        name = head.split(b'name="')[1].split(b'"')[0].decode()
        if b"filename=" in head:
            fields.append((name, "FILE:" + value.rstrip(b"\r\n").decode(errors="replace")))
        else:
            fields.append((name, value.rstrip(b"\r\n").decode()))
    return fields


def eleven(recorder: Recorder, **kwargs) -> tuple[ElevenLabsSpeechToText, FakeAudioConverter]:
    converter = FakeAudioConverter()
    return (
        ElevenLabsSpeechToText(KEY, converter, transport=recorder.transport(), **kwargs),
        converter,
    )


def aisha(recorder: Recorder) -> tuple[AishaSpeechToText, FakeAudioConverter]:
    converter = FakeAudioConverter()
    return AishaSpeechToText(KEY, converter, transport=recorder.transport()), converter


ELEVEN_OK = {
    "text": " ikki kilo olma ",
    "language_code": "uzb",
    "language_probability": 0.99,
    "words": [
        {"text": "ikki", "type": "word", "logprob": math.log(0.9)},
        {"text": " ", "type": "spacing", "logprob": math.log(0.1)},
        {"text": "olma", "type": "word", "logprob": math.log(0.7)},
    ],
}


async def test_elevenlabs_posts_pcm_multipart_with_key_header_model_and_language():
    recorder = Recorder(body=ELEVEN_OK)
    stt, converter = eleven(recorder)
    result = await stt.transcribe(b"ogg", "audio/ogg", ["Olma", "Non"], "uz")
    request = recorder.requests[0]
    assert str(request.url) == ELEVENLABS_URL
    assert request.method == "POST"
    assert request.headers["xi-api-key"] == KEY
    fields = form_fields(request)
    assert ("model_id", "scribe_v2") in fields
    assert ("file_format", "pcm_s16le_16") in fields
    assert ("language_code", "uzb") in fields
    assert ("file", "FILE:pcm:ogg") in fields
    assert [v for k, v in fields if k == "keyterms"] == ["Olma", "Non"]
    assert converter.calls == [("pcm", b"ogg")]
    assert result.text == "ikki kilo olma"
    assert result.language == "uz"
    assert result.confidence == pytest.approx(0.8)
    assert result.provider == "elevenlabs"


@pytest.mark.parametrize(
    ("locale", "auto", "expected"),
    [("uz", False, "uzb"), ("ru", False, "rus"), (None, False, None), ("uz", True, None)],
)
async def test_elevenlabs_language_code_follows_locale_or_is_omitted_for_auto_detect(
    locale, auto, expected
):
    recorder = Recorder(body=ELEVEN_OK)
    stt, _ = eleven(recorder, auto_language=auto)
    await stt.transcribe(b"a", "audio/ogg", [], locale)
    fields = form_fields(recorder.requests[0])
    codes = [v for k, v in fields if k == "language_code"]
    assert codes == ([expected] if expected else [])
    assert ("model_id", "scribe_v2") in fields


def test_keyterms_are_capped_at_1000_deduplicated_and_at_most_50_chars():
    hints = ["Olma", "olma", "  Qizil   olma ", "x" * 51, ""] + [f"p{i}" for i in range(2000)]
    terms = keyterms(hints)
    assert len(terms) == 1000
    assert terms[:3] == ["Olma", "Qizil olma", "p0"]
    assert all(len(t) <= 50 for t in terms)


async def test_aisha_posts_wav_multipart_with_key_header_and_language():
    recorder = Recorder(body={"id": 1, "transcript": "bir non", "duration": 2})
    stt, converter = aisha(recorder)
    result = await stt.transcribe(b"ogg", "audio/ogg", ["Non"], "ru")
    request = recorder.requests[0]
    assert str(request.url) == AISHA_URL
    assert request.headers["x-api-key"] == KEY
    fields = form_fields(request)
    assert ("language", "ru") in fields
    assert ("audio", "FILE:wav:ogg") in fields
    assert converter.calls == [("wav", b"ogg")]
    assert (result.text, result.language, result.confidence, result.provider) == (
        "bir non",
        "ru",
        None,
        "aisha",
    )


@pytest.mark.parametrize("locale", [None, "en", "uz"])
async def test_aisha_defaults_language_to_uz(locale):
    recorder = Recorder(body={"transcript": "non"})
    stt, _ = aisha(recorder)
    await stt.transcribe(b"a", "audio/ogg", [], locale)
    assert ("language", "uz") in form_fields(recorder.requests[0])


ERROR_CASES = [
    (400, SttRejected),
    (402, SttRejected),
    (403, SttRejected),
    (422, SttRejected),
    (429, SttUnavailable),
    (500, SttUnavailable),
    (503, SttUnavailable),
]


@pytest.mark.parametrize("factory", [eleven, aisha])
@pytest.mark.parametrize(("status", "error"), ERROR_CASES)
async def test_provider_http_errors_map_to_retryable_or_rejected(factory, status, error, caplog):
    recorder = Recorder(status=status, body={"detail": [{"msg": "bad"}]})
    stt, _ = factory(recorder)
    with caplog.at_level(logging.DEBUG), pytest.raises(error) as raised:
        await stt.transcribe(b"a", "audio/ogg", ["Olma"], "uz")
    assert KEY not in str(raised.value)
    assert KEY not in repr(raised.value.__cause__)
    assert KEY not in caplog.text
    assert KEY not in repr(stt)


@pytest.mark.parametrize("factory", [eleven, aisha])
@pytest.mark.parametrize(
    "exc",
    [httpx.ReadTimeout("slow"), httpx.ConnectTimeout("slow"), httpx.ConnectError("down")],
)
async def test_timeouts_and_network_errors_are_retryable(factory, exc, caplog):
    stt, _ = factory(Recorder(exc=exc))
    with caplog.at_level(logging.DEBUG), pytest.raises(SttUnavailable) as raised:
        await stt.transcribe(b"a", "audio/ogg", [], "uz")
    assert raised.value.__cause__ is None
    assert KEY not in str(raised.value)
    assert KEY not in caplog.text


@pytest.mark.parametrize(
    ("factory", "body"),
    [(eleven, {"text": "  ", "language_code": "uzb"}), (aisha, {"transcript": ""})],
)
async def test_empty_transcript_is_rejected(factory, body):
    stt, _ = factory(Recorder(body=body))
    with pytest.raises(SttRejected):
        await stt.transcribe(b"a", "audio/ogg", [], "uz")


@pytest.mark.parametrize("factory", [eleven, aisha])
async def test_conversion_failure_stops_before_any_request(factory):
    recorder = Recorder(body=ELEVEN_OK)
    stt, converter = factory(recorder)
    converter.fail_with = AudioConversionFailed()
    with pytest.raises(AudioConversionFailed):
        await stt.transcribe(b"a", "audio/ogg", [], "uz")
    assert recorder.requests == []


async def test_fake_speech_to_text_replays_script_and_records_calls():
    fake = FakeSpeechToText()
    fake.next_text("ikki non")
    fake.next_error(SttUnavailable())
    first = await fake.transcribe(b"a", "audio/ogg", ["Non"], "uz")
    assert (first.text, first.provider) == ("ikki non", "fake")
    with pytest.raises(SttUnavailable):
        await fake.transcribe(b"b", "audio/ogg", [], "ru")
    assert [c.language for c in fake.calls] == ["uz", "ru"]


def test_stt_settings_are_registered_with_defaults():
    by_key = REGISTRY
    assert by_key["voice.stt_provider"].default == "fake"
    assert by_key["voice.stt_provider"].options == ("fake", "elevenlabs", "aisha")
    assert by_key["voice.stt_timeout_seconds"].default == 30
    assert by_key["voice.elevenlabs_model"].default == "scribe_v2"
    assert by_key["voice.stt_auto_language"].default is False
    for key in ("voice.stt_provider", "voice.stt_timeout_seconds", "voice.elevenlabs_model"):
        assert by_key[key].label
        assert by_key[key].description


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (None, None),
        ([], None),
        ([{"text": " ", "type": "spacing", "logprob": 0.0}], None),
        ([{"text": "non", "type": "word"}], None),
        ([{"text": "non", "type": "word", "logprob": 0.0}], 1.0),
        (
            [
                {"text": "a", "type": "word", "logprob": math.log(0.5)},
                {"text": "b", "type": "word", "logprob": math.log(0.3)},
            ],
            0.4,
        ),
    ],
)
async def test_elevenlabs_confidence_is_mean_word_probability_never_language_probability(
    words, expected
):
    body = {"text": "non", "language_code": "uzb", "language_probability": 0.99}
    if words is not None:
        body["words"] = words
    stt, _ = eleven(Recorder(body=body))
    result = await stt.transcribe(b"a", "audio/ogg", [], "uz")
    if expected is None:
        assert result.confidence is None
    else:
        assert result.confidence == pytest.approx(expected)


@pytest.mark.parametrize(
    ("detected", "locale", "expected"),
    [("uzb", "ru", "uz"), ("rus", "uz", "ru"), ("eng", "uz", "eng"), (None, "ru", "ru")],
)
async def test_elevenlabs_language_maps_back_to_the_same_codes_as_aisha(detected, locale, expected):
    body = {"text": "non", "language_code": detected}
    stt, _ = eleven(Recorder(body=body))
    eleven_result = await stt.transcribe(b"a", "audio/ogg", [], locale)
    assert eleven_result.language == expected
    if expected in ("uz", "ru"):
        aisha_stt, _ = aisha(Recorder(body={"transcript": "non"}))
        assert (await aisha_stt.transcribe(b"a", "audio/ogg", [], expected)).language == expected


async def test_elevenlabs_keyterms_are_not_sent_for_a_model_without_keyterm_support():
    recorder = Recorder(body=ELEVEN_OK)
    stt, _ = eleven(recorder, model="scribe_v1")
    await stt.transcribe(b"a", "audio/ogg", ["Olma"], "uz")
    assert [k for k, _ in form_fields(recorder.requests[0]) if k == "keyterms"] == []


def test_elevenlabs_model_setting_offers_only_keyterm_capable_models():
    assert REGISTRY["voice.elevenlabs_model"].options == ("scribe_v2",)


def test_audio_timeout_setting_is_registered_with_default_20():
    definition = REGISTRY["voice.audio_timeout_seconds"]
    assert definition.default == 20
    assert definition.label
    assert definition.description


class StubSettings:
    def __init__(self, **values):
        self.values = {
            "voice.stt_provider": "fake",
            "voice.stt_timeout_seconds": 42,
            "voice.audio_timeout_seconds": 17,
            "voice.max_seconds": 60,
            "voice.elevenlabs_model": "scribe_v2",
            "voice.stt_auto_language": False,
            "voice.elevenlabs_api_key": None,
            "voice.aisha_api_key": None,
        }
        self.values.update(values)

    async def get(self, key, store_id):
        return self.values[key]


async def test_stt_selector_builds_elevenlabs_with_model_timeout_auto_language_and_stripped_key():
    settings = StubSettings(
        **{
            "voice.stt_provider": "elevenlabs",
            "voice.elevenlabs_api_key": f"  {KEY}\n",
            "voice.stt_auto_language": True,
        }
    )
    stt = await stt_selector()(settings, "store")
    assert isinstance(stt, ElevenLabsSpeechToText)
    assert stt._api_key == KEY
    assert stt._model == "scribe_v2"
    assert stt._timeout == 42.0
    assert stt._auto_language is True
    assert isinstance(stt._converter, FfmpegAudioConverter)
    assert stt._converter._timeout == 17.0
    assert stt._converter._max_seconds == 65.0


async def test_stt_selector_builds_aisha_with_timeout_and_stripped_key():
    settings = StubSettings(**{"voice.stt_provider": "aisha", "voice.aisha_api_key": f" {KEY} "})
    stt = await stt_selector()(settings, "store")
    assert isinstance(stt, AishaSpeechToText)
    assert stt._api_key == KEY
    assert stt._timeout == 42.0


@pytest.mark.parametrize(
    ("provider", "key_setting"),
    [("elevenlabs", "voice.elevenlabs_api_key"), ("aisha", "voice.aisha_api_key")],
)
@pytest.mark.parametrize("key", [None, "", "   \n"])
async def test_stt_selector_returns_none_for_a_missing_or_blank_key(provider, key_setting, key):
    settings = StubSettings(**{"voice.stt_provider": provider, key_setting: key})
    assert await stt_selector()(settings, "store") is None


async def test_stt_selector_returns_none_for_the_fake_provider_even_with_keys():
    settings = StubSettings(
        **{
            "voice.elevenlabs_api_key": KEY,
            "voice.aisha_api_key": KEY,
            "voice.stt_provider": "fake",
        }
    )
    assert await stt_selector()(settings, "store") is None


async def test_stt_selector_returns_the_injected_override():
    fake = FakeSpeechToText()
    assert await stt_selector(fake)(StubSettings(), "store") is fake
