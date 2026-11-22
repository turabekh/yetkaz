import pytest

from app.core.voice.app_intake import audio_matches, clean_key
from app.core.voice.errors import VoiceIdempotencyInvalid

CASES = [
    ("audio/webm", b"\x1a\x45\xdf\xa3rest", True),
    ("audio/webm", b"OggSrest", False),
    ("audio/ogg", b"OggS\x00rest", True),
    ("audio/ogg", b"\x1a\x45\xdf\xa3", False),
    ("audio/mp4", b"\x00\x00\x00\x18ftypM4A ", True),
    ("audio/mp4", b"ftyp\x00\x00\x00\x18", False),
    ("audio/aac", b"\xff\xf1\x50\x80", True),
    ("audio/aac", b"\xff\xe1", False),
    ("audio/mpeg", b"ID3\x04\x00", True),
    ("audio/mpeg", b"\xff\xfb\x90\x00", True),
    ("audio/mpeg", b"RIFF", False),
    ("audio/mpeg", b"", False),
]


@pytest.mark.parametrize(("mime", "data", "ok"), CASES)
def test_declared_type_must_match_the_magic_bytes(mime, data, ok):
    assert audio_matches(mime, data) is ok


def test_idempotency_keys_over_64_chars_are_refused_not_truncated():
    assert clean_key(" k ") == "k"
    assert clean_key("") is None
    assert clean_key("a" * 64) == "a" * 64
    with pytest.raises(VoiceIdempotencyInvalid):
        clean_key("a" * 65)
