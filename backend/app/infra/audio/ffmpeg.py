import asyncio
from contextlib import suppress

from app.core.voice.audio import AudioConversionFailed

PCM_ARGS = ("-f", "s16le", "-acodec", "pcm_s16le")
WAV_ARGS = ("-f", "wav", "-acodec", "pcm_s16le")
INPUT_FORMATS = {
    "audio/ogg": "ogg",
    "audio/opus": "ogg",
    "audio/webm": "webm",
    "audio/mp4": "mp4",
    "audio/aac": "aac",
    "audio/mpeg": "mp3",
}


def input_format(mime: str) -> str:
    base = mime.split(";", 1)[0].strip().lower()
    if base not in INPUT_FORMATS:
        raise AudioConversionFailed(message="Unsupported audio type.")
    return INPUT_FORMATS[base]


class FfmpegAudioConverter:
    def __init__(
        self,
        binary: str = "ffmpeg",
        timeout_seconds: float = 20.0,
        max_seconds: float = 125.0,
    ) -> None:
        self._binary = binary
        self._timeout = timeout_seconds
        self._max_seconds = max_seconds

    async def to_pcm16k(self, audio: bytes, mime: str = "audio/ogg") -> bytes:
        return await self._run(audio, PCM_ARGS, mime)

    async def to_wav16k(self, audio: bytes, mime: str = "audio/ogg") -> bytes:
        return await self._run(audio, WAV_ARGS, mime)

    async def _run(self, audio: bytes, output_args: tuple[str, ...], mime: str) -> bytes:
        if not audio:
            raise AudioConversionFailed(message="Empty audio.")
        source = input_format(mime)
        args = [
            self._binary,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "pipe",
            "-f",
            source,
            "-i",
            "pipe:0",
            "-vn",
            "-t",
            f"{self._max_seconds:g}",
            "-ac",
            "1",
            "-ar",
            "16000",
            *output_args,
            "pipe:1",
        ]
        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise AudioConversionFailed(message="ffmpeg could not be started.") from exc
        try:
            out, _ = await asyncio.wait_for(process.communicate(audio), timeout=self._timeout)
        except TimeoutError as exc:
            await self._kill(process)
            raise AudioConversionFailed(message="ffmpeg timed out.") from exc
        except asyncio.CancelledError:
            await self._kill(process)
            raise
        if process.returncode != 0 or not out:
            raise AudioConversionFailed(message="ffmpeg could not decode the audio.")
        return out

    async def _kill(self, process: asyncio.subprocess.Process) -> None:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()
