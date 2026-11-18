from app.core.storage.keys import check_key


class MemoryFileStorage:
    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        check_key(key)
        self.files[key] = (bytes(data), content_type)

    async def get(self, key: str) -> tuple[bytes, str] | None:
        check_key(key)
        return self.files.get(key)

    async def delete(self, key: str) -> None:
        check_key(key)
        self.files.pop(key, None)
