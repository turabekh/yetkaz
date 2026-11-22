import shutil
import subprocess

import pytest

from app.core.voice.audio import AudioConversionFailed
from app.infra.audio.ffmpeg import FfmpegAudioConverter, input_format

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")

ENCODINGS = {
    "audio/webm;codecs=opus": ("libopus", "webm"),
    "audio/mp4": ("aac", "mp4"),
    "audio/aac": ("aac", "adts"),
    "audio/ogg": ("libopus", "ogg"),
}


def tone(codec: str, container: str, seconds: float = 1.0) -> bytes:
    extra = ["-movflags", "frag_keyframe+empty_moov"] if container == "mp4" else []
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={seconds}:sample_rate=48000",
            "-c:a",
            codec,
            *extra,
            "-f",
            container,
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    return result.stdout


@pytest.mark.parametrize("mime", list(ENCODINGS))
async def test_browser_recordings_convert_to_16k_mono_pcm(mime):
    codec, container = ENCODINGS[mime]
    pcm = await FfmpegAudioConverter().to_pcm16k(tone(codec, container), mime)
    seconds = len(pcm) / (16000 * 2)
    assert 0.8 < seconds < 1.2


@pytest.mark.parametrize("mime", ["audio/webm", "audio/mp4"])
async def test_browser_recordings_convert_to_wav(mime):
    codec, container = ENCODINGS["audio/webm;codecs=opus" if mime == "audio/webm" else mime]
    wav = await FfmpegAudioConverter().to_wav16k(tone(codec, container), mime)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"


async def test_audio_declared_with_the_wrong_container_is_refused():
    webm = tone("libopus", "webm")
    with pytest.raises(AudioConversionFailed):
        await FfmpegAudioConverter().to_pcm16k(webm, "audio/mp4")


@pytest.mark.parametrize(
    ("mime", "expected"),
    [
        ("audio/webm;codecs=opus", "webm"),
        ("AUDIO/MP4", "mp4"),
        ("audio/aac", "aac"),
        ("audio/mpeg", "mp3"),
        ("audio/ogg; codecs=opus", "ogg"),
    ],
)
def test_input_format_follows_the_mime_type(mime, expected):
    assert input_format(mime) == expected


def test_unknown_mime_is_refused_before_ffmpeg_runs():
    with pytest.raises(AudioConversionFailed):
        input_format("video/quicktime")
