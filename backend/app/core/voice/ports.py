from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from app.core.voice.entities import VoiceRequest, VoiceStatus


class VoiceRequestRepo(Protocol):
    async def add_once(self, request: VoiceRequest) -> bool: ...

    async def get(self, store_id: str, request_id: str) -> VoiceRequest | None: ...

    async def by_idempotency(
        self, store_id: str, user_id: str, key: str
    ) -> VoiceRequest | None: ...

    async def by_message(
        self, store_id: str, chat_id: int, message_id: int
    ) -> VoiceRequest | None: ...

    async def set_audio(
        self, store_id: str, request_id: str, audio_key: str, size_bytes: int, now: datetime
    ) -> None: ...

    async def set_status(
        self,
        store_id: str,
        request_id: str,
        status: VoiceStatus,
        error: str | None,
        now: datetime,
    ) -> None: ...

    async def set_transcript(
        self,
        store_id: str,
        request_id: str,
        text: str,
        language: str | None,
        confidence: Decimal | None,
        provider: str,
        now: datetime,
    ) -> None: ...

    async def set_parsed(
        self, store_id: str, request_id: str, parsed: dict[str, Any], now: datetime
    ) -> None: ...

    async def set_match(
        self,
        store_id: str,
        request_id: str,
        parsed: dict[str, Any],
        confidence: Decimal,
        now: datetime,
    ) -> None: ...

    async def count_since(self, store_id: str, user_id: str, since: datetime) -> int: ...

    async def latest_for_channel(
        self, store_id: str, user_id: str, channel: str
    ) -> VoiceRequest | None: ...


class VoiceHintRepo(Protocol):
    async def popular_product_names(
        self, store_id: str, since: datetime, limit: int
    ) -> list[str]: ...

    async def customer_aliases(self, store_id: str, user_id: str, limit: int) -> list[str]: ...
