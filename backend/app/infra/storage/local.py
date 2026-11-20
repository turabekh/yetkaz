import asyncio
import os
import tempfile
from pathlib import Path

from app.core.storage.keys import InvalidStorageKey, check_key

TYPES = {
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".ogg": "audio/ogg",
}


class LocalFileStorage:
    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def path(self, key: str) -> Path:
        target = self.root.joinpath(*check_key(key)).resolve()
        if not target.is_relative_to(self.root) or target == self.root:
            raise InvalidStorageKey(key)
        return target

    def write(self, key: str, data: bytes) -> None:
        target = self.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            os.replace(temp, target)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise

    def read(self, key: str) -> tuple[bytes, str] | None:
        target = self.path(key)
        if not target.is_file():
            return None
        return target.read_bytes(), TYPES.get(target.suffix, "application/octet-stream")

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(self.write, key, data)

    async def get(self, key: str) -> tuple[bytes, str] | None:
        return await asyncio.to_thread(self.read, key)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.path(key).unlink, missing_ok=True)
