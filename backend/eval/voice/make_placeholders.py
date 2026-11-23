import json
import subprocess
import sys
from pathlib import Path

from eval.voice.manifest import MANIFEST_PATH

PLACEHOLDER_DIR = (MANIFEST_PATH.parent / "samples" / "placeholder").resolve()
HARNESS_ERROR = 2

TONE_SECONDS = 1.0
BASE_HZ = 330
STEP_HZ = 55


def tone_command(index: int, target: Path) -> list[str]:
    frequency = BASE_HZ + STEP_HZ * index
    return [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={frequency}:duration={TONE_SECONDS}:sample_rate=16000",
        "-ac",
        "1",
        "-c:a",
        "libopus",
        "-b:a",
        "16k",
        "-map_metadata",
        "-1",
        "-fflags",
        "+bitexact",
        "-flags:a",
        "+bitexact",
        str(target),
    ]


def placeholder_target(file: str) -> Path | None:
    target = (MANIFEST_PATH.parent / file).resolve()
    return target if target.is_relative_to(PLACEHOLDER_DIR) else None


def write_placeholders(manifest: Path = MANIFEST_PATH) -> list[Path]:
    samples = json.loads(manifest.read_text(encoding="utf-8"))
    written: list[Path] = []
    for index, sample in enumerate(samples):
        target = placeholder_target(sample["file"])
        if target is None:
            print(f"skipped {sample['file']}: not under samples/placeholder/")
            continue
        PLACEHOLDER_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(tone_command(index, target), check=True)
        written.append(target)
        print(f"wrote {target.name}")
    return written


def main(manifest: Path = MANIFEST_PATH) -> int:
    try:
        write_placeholders(manifest)
    except Exception as error:
        print(f"make_placeholders: {type(error).__name__}: {error}", file=sys.stderr)
        return HARNESS_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main())
