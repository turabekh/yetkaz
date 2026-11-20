import asyncio
import shutil
import subprocess
import wave
from io import BytesIO

import pytest

from app.core.voice.audio import AudioConversionFailed
from app.infra.audio.ffmpeg import FfmpegAudioConverter

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


def opus_sample(seconds: int) -> bytes:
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
            "-ac",
            "2",
            "-c:a",
            "libopus",
            "-f",
            "ogg",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    return result.stdout


@pytest.fixture(scope="module")
def opus_note() -> bytes:
    return opus_sample(1)


async def test_ogg_opus_converts_to_16khz_mono_s16le_pcm(opus_note):
    pcm = await FfmpegAudioConverter().to_pcm16k(opus_note)
    samples = len(pcm) // 2
    assert len(pcm) % 2 == 0
    assert 15000 <= samples <= 17000


async def test_ogg_opus_converts_to_16khz_mono_wav(opus_note):
    data = await FfmpegAudioConverter().to_wav16k(opus_note)
    with wave.open(BytesIO(_fix_wav_sizes(data))) as wav:
        assert wav.getframerate() == 16000
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert 15000 <= wav.getnframes() <= 17000


async def test_garbage_audio_raises_conversion_failed():
    with pytest.raises(AudioConversionFailed):
        await FfmpegAudioConverter().to_pcm16k(b"not audio at all" * 10)


async def test_empty_audio_raises_conversion_failed():
    with pytest.raises(AudioConversionFailed):
        await FfmpegAudioConverter().to_wav16k(b"")


async def test_missing_binary_raises_conversion_failed(opus_note):
    with pytest.raises(AudioConversionFailed):
        await FfmpegAudioConverter(binary="/nonexistent/ffmpeg").to_pcm16k(opus_note)


async def test_slow_conversion_times_out_as_conversion_failed(opus_note):
    with pytest.raises(AudioConversionFailed):
        await FfmpegAudioConverter(timeout_seconds=0.000001).to_pcm16k(opus_note)


def _fix_wav_sizes(data: bytes) -> bytes:
    index = data.find(b"data")
    payload = len(data) - index - 8
    fixed = bytearray(data)
    fixed[4:8] = (len(data) - 8).to_bytes(4, "little")
    fixed[index + 4 : index + 8] = payload.to_bytes(4, "little")
    return bytes(fixed)


async def test_audio_longer_than_the_cap_comes_out_truncated():
    pcm = await FfmpegAudioConverter(max_seconds=2).to_pcm16k(opus_sample(6))
    samples = len(pcm) // 2
    assert 31000 <= samples <= 33000


async def test_non_ogg_input_is_refused_because_the_demuxer_is_forced():
    wav = await FfmpegAudioConverter().to_wav16k(opus_sample(1))
    with pytest.raises(AudioConversionFailed):
        await FfmpegAudioConverter().to_pcm16k(wav)


async def test_cancelled_conversion_kills_ffmpeg_and_reraises(monkeypatch, opus_note):
    started: list[asyncio.subprocess.Process] = []
    running = asyncio.Event()
    real_exec = asyncio.create_subprocess_exec

    async def spy(*args, **kwargs):
        process = await real_exec(*args, **kwargs)
        started.append(process)
        running.set()
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    task = asyncio.create_task(FfmpegAudioConverter().to_pcm16k(opus_note * 2000))
    await running.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert started[0].returncode is not None
