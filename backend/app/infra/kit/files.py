from pathlib import Path

from app.core.dev.errors import KitFileTooLarge

MAX_FILE_BYTES = 2_000_000
MAX_LISTING = 200
TAIL_SUFFIXES = (".jsonl",)


def tail(path: Path, size: int) -> str:
    with path.open("rb") as handle:
        handle.seek(size - MAX_FILE_BYTES)
        chunk = handle.read(MAX_FILE_BYTES)
    _, _, rest = chunk.partition(b"\n")
    return rest.decode("utf-8", errors="replace")


class RepoKitFiles:
    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def inside(self, relative: str) -> Path | None:
        try:
            path = (self.root / relative).resolve()
            path.relative_to(self.root)
        except (OSError, ValueError, RuntimeError):
            return None
        if path.name.startswith(".env"):
            return None
        return path

    def load(self, path: Path, relative: str) -> str | None:
        try:
            if not path.is_file():
                return None
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                if path.suffix in TAIL_SUFFIXES:
                    return tail(path, size)
                raise KitFileTooLarge(relative)
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def read(self, relative: str) -> str | None:
        path = self.inside(relative)
        return None if path is None else self.load(path, relative)

    def listing(self, relative_dir: str, pattern: str) -> list[tuple[str, str]]:
        directory = self.inside(relative_dir)
        if directory is None:
            return []
        found: list[tuple[str, str]] = []
        try:
            paths = sorted(directory.glob(pattern))[:MAX_LISTING]
        except OSError:
            return []
        for path in paths:
            name = path.relative_to(directory).as_posix()
            relative = f"{relative_dir}/{name}"
            if self.inside(relative) is None:
                continue
            try:
                content = self.load(path, relative)
            except KitFileTooLarge:
                continue
            if content is not None:
                found.append((name.removesuffix(".md"), content))
        return found
