from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import String, and_, cast, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.voice.entities import VoiceRequest, VoiceStatus
from app.core.voice.retention import StoredAudio
from app.core.voice.stuck import StuckRequest
from app.infra.db.models import (
    JobRow,
    OrderItemRow,
    OrderRow,
    ProductAliasRow,
    ProductRow,
    VoiceRequestRow,
)


def to_request(row: VoiceRequestRow) -> VoiceRequest:
    return VoiceRequest(
        id=row.id,
        store_id=row.store_id,
        user_id=row.user_id,
        telegram_chat_id=row.telegram_chat_id,
        telegram_message_id=row.telegram_message_id,
        telegram_file_id=row.telegram_file_id,
        telegram_file_unique_id=row.telegram_file_unique_id,
        duration_seconds=row.duration_seconds,
        status=VoiceStatus(row.status),
        created_at=row.created_at,
        updated_at=row.updated_at,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        audio_key=row.audio_key,
        provider=row.provider,
        transcript=row.transcript,
        transcript_language=row.transcript_language,
        parsed=row.parsed,
        confidence=row.confidence,
        error=row.error,
        operator_id=row.operator_id,
        cart_id=row.cart_id,
        kind=row.kind,
        channel=row.channel,
        idempotency_key=row.idempotency_key,
        audio_deleted_at=row.audio_deleted_at,
    )


class SqlVoiceRequestRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def add_once(self, request: VoiceRequest) -> bool:
        statement = (
            insert(VoiceRequestRow)
            .values(
                id=request.id,
                store_id=request.store_id,
                user_id=request.user_id,
                telegram_chat_id=request.telegram_chat_id,
                telegram_message_id=request.telegram_message_id,
                telegram_file_id=request.telegram_file_id,
                telegram_file_unique_id=request.telegram_file_unique_id,
                duration_seconds=request.duration_seconds,
                mime_type=request.mime_type,
                size_bytes=request.size_bytes,
                kind=request.kind,
                channel=request.channel,
                idempotency_key=request.idempotency_key,
                audio_key=request.audio_key,
                provider=request.provider,
                transcript=request.transcript,
                transcript_language=request.transcript_language,
                parsed=request.parsed,
                status=request.status.value,
                created_at=request.created_at,
                updated_at=request.updated_at,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    VoiceRequestRow.store_id,
                    VoiceRequestRow.user_id,
                    VoiceRequestRow.idempotency_key,
                ]
                if request.idempotency_key is not None
                else None
            )
            .returning(VoiceRequestRow.id)
        )
        return (await self.session.scalar(statement)) is not None

    async def latest_for_channel(
        self, store_id: str, user_id: str, channel: str
    ) -> VoiceRequest | None:
        row = await self.session.scalar(
            select(VoiceRequestRow)
            .where(
                VoiceRequestRow.store_id == store_id,
                VoiceRequestRow.user_id == user_id,
                VoiceRequestRow.channel == channel,
            )
            .order_by(VoiceRequestRow.created_at.desc(), VoiceRequestRow.id.desc())
            .limit(1)
            .execution_options(populate_existing=True)
        )
        return to_request(row) if row else None

    async def get(self, store_id: str, request_id: str) -> VoiceRequest | None:
        row = await self.session.scalar(
            select(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .execution_options(populate_existing=True)
        )
        return to_request(row) if row else None

    async def by_idempotency(self, store_id: str, user_id: str, key: str) -> VoiceRequest | None:
        row = await self.session.scalar(
            select(VoiceRequestRow)
            .where(
                VoiceRequestRow.store_id == store_id,
                VoiceRequestRow.user_id == user_id,
                VoiceRequestRow.idempotency_key == key,
            )
            .execution_options(populate_existing=True)
        )
        return to_request(row) if row else None

    async def by_message(self, store_id: str, chat_id: int, message_id: int) -> VoiceRequest | None:
        row = await self.session.scalar(
            select(VoiceRequestRow)
            .where(
                VoiceRequestRow.store_id == store_id,
                VoiceRequestRow.telegram_chat_id == chat_id,
                VoiceRequestRow.telegram_message_id == message_id,
            )
            .execution_options(populate_existing=True)
        )
        return to_request(row) if row else None

    async def set_audio(
        self, store_id: str, request_id: str, audio_key: str, size_bytes: int, now: datetime
    ) -> None:
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(audio_key=audio_key, size_bytes=size_bytes, updated_at=now)
        )

    async def set_status(
        self,
        store_id: str,
        request_id: str,
        status: VoiceStatus,
        error: str | None,
        now: datetime,
    ) -> None:
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(status=status.value, error=error, updated_at=now)
        )

    async def count_since(self, store_id: str, user_id: str, since: datetime) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(VoiceRequestRow)
                .where(
                    VoiceRequestRow.store_id == store_id,
                    VoiceRequestRow.user_id == user_id,
                    VoiceRequestRow.created_at >= since,
                )
            )
            or 0
        )

    async def set_transcript(
        self,
        store_id: str,
        request_id: str,
        text: str,
        language: str | None,
        confidence: Decimal | None,
        provider: str,
        now: datetime,
    ) -> None:
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(
                status=VoiceStatus.TRANSCRIBED.value,
                transcript=text,
                transcript_language=language,
                parsed={"transcript_confidence": None if confidence is None else str(confidence)},
                confidence=None,
                provider=provider,
                error=None,
                updated_at=now,
            )
        )

    async def set_parsed(
        self, store_id: str, request_id: str, parsed: dict[str, Any], now: datetime
    ) -> None:
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(parsed=parsed, updated_at=now)
        )

    async def set_match(
        self,
        store_id: str,
        request_id: str,
        parsed: dict[str, Any],
        confidence: Decimal,
        now: datetime,
    ) -> None:
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(parsed=parsed, confidence=confidence, updated_at=now)
        )


class SqlVoiceHintRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def popular_product_names(self, store_id: str, since: datetime, limit: int) -> list[str]:
        recent = (
            select(OrderItemRow.product_id, func.count().label("n"))
            .join(OrderRow, OrderRow.id == OrderItemRow.order_id)
            .where(
                OrderItemRow.store_id == store_id,
                OrderRow.store_id == store_id,
                OrderRow.placed_at >= since,
            )
            .group_by(OrderItemRow.product_id)
            .subquery()
        )
        rows = await self.session.execute(
            select(ProductRow.name_uz, ProductRow.name_ru)
            .outerjoin(recent, recent.c.product_id == ProductRow.id)
            .where(ProductRow.store_id == store_id, ProductRow.active.is_(True))
            .order_by(func.coalesce(recent.c.n, 0).desc(), ProductRow.name_uz, ProductRow.id)
            .limit(limit)
        )
        names: list[str] = []
        for name_uz, name_ru in rows:
            names.append(name_uz)
            if name_ru and name_ru != name_uz:
                names.append(name_ru)
        return names

    async def customer_aliases(self, store_id: str, user_id: str, limit: int) -> list[str]:
        ordered = (
            select(OrderItemRow.product_id)
            .join(OrderRow, OrderRow.id == OrderItemRow.order_id)
            .where(
                OrderItemRow.store_id == store_id,
                OrderRow.store_id == store_id,
                OrderRow.customer_id == user_id,
            )
            .distinct()
        )
        rows = await self.session.scalars(
            select(ProductAliasRow.text)
            .where(
                ProductAliasRow.store_id == store_id,
                ProductAliasRow.product_id.in_(ordered),
            )
            .order_by(ProductAliasRow.hits.desc(), ProductAliasRow.text)
            .limit(limit)
        )
        return list(rows)


class SqlRetentionRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def audio_older_than(
        self,
        store_id: str,
        cutoff: datetime,
        after: tuple[datetime, str] | None,
        limit: int,
    ) -> list[StoredAudio]:
        query = select(
            VoiceRequestRow.id, VoiceRequestRow.audio_key, VoiceRequestRow.created_at
        ).where(
            VoiceRequestRow.store_id == store_id,
            VoiceRequestRow.audio_key.is_not(None),
            VoiceRequestRow.created_at < cutoff,
        )
        if after is not None:
            at, last_id = after
            query = query.where(
                or_(
                    VoiceRequestRow.created_at > at,
                    and_(VoiceRequestRow.created_at == at, VoiceRequestRow.id > last_id),
                )
            )
        query = query.order_by(VoiceRequestRow.created_at, VoiceRequestRow.id).limit(limit)
        rows = (await self.session.execute(query)).all()
        return [StoredAudio(id=r.id, audio_key=r.audio_key, created_at=r.created_at) for r in rows]

    async def mark_audio_deleted(self, store_id: str, ids: list[str], at: datetime) -> int:
        result = await self.session.execute(
            update(VoiceRequestRow)
            .where(
                VoiceRequestRow.store_id == store_id,
                VoiceRequestRow.id.in_(ids),
                VoiceRequestRow.audio_key.is_not(None),
            )
            .values(audio_key=None, audio_deleted_at=at, updated_at=VoiceRequestRow.updated_at)
        )
        return int(result.rowcount or 0)


STUCK_STATUSES = (VoiceStatus.RECEIVED.value, VoiceStatus.TRANSCRIBED.value)
PENDING_JOB_STATUSES = ("queued", "running")


class SqlStuckRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def stuck(self, store_id: str, cutoff: datetime, limit: int) -> list[StuckRequest]:
        pending_job = (
            select(JobRow.id)
            .where(
                JobRow.store_id == store_id,
                JobRow.kind == "voice.process",
                JobRow.status.in_(PENDING_JOB_STATUSES),
                JobRow.payload["request_id"].astext == cast(VoiceRequestRow.id, String),
            )
            .exists()
        )
        query = (
            select(
                VoiceRequestRow.id,
                VoiceRequestRow.sweep_requeued_at,
                VoiceRequestRow.created_at,
            )
            .where(
                VoiceRequestRow.store_id == store_id,
                VoiceRequestRow.status.in_(STUCK_STATUSES),
                VoiceRequestRow.updated_at < cutoff,
                ~pending_job,
            )
            .order_by(VoiceRequestRow.updated_at, VoiceRequestRow.id)
            .limit(limit)
            .with_for_update(of=VoiceRequestRow, skip_locked=True)
        )
        rows = (await self.session.execute(query)).all()
        return [
            StuckRequest(id=r.id, requeued_at=r.sweep_requeued_at, created_at=r.created_at)
            for r in rows
        ]

    async def mark_requeued(self, store_id: str, request_id: str, at: datetime) -> None:
        await self.session.execute(
            update(VoiceRequestRow)
            .where(VoiceRequestRow.store_id == store_id, VoiceRequestRow.id == request_id)
            .values(sweep_requeued_at=at, updated_at=VoiceRequestRow.updated_at)
        )
