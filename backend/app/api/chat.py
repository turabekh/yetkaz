from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.orders.chat import CLIENT_ID_MAX, ChatMessage, ChatThread

TEXT_BODY_MAX = 4000


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(max_length=TEXT_BODY_MAX)]
    client_id: Annotated[str, Field(min_length=1, max_length=CLIENT_ID_MAX)]


class MessageOut(BaseModel):
    id: str
    sender: Literal["customer", "store"]
    kind: Literal["text", "voice"]
    text: str | None
    audio_url: str | None
    duration_ms: int | None
    created_at: datetime
    read: bool
    mine: bool
    client_id: str | None = None


class ThreadOut(BaseModel):
    messages: list[MessageOut]
    can_send: bool
    closed_reason: Literal["disabled", "closed"] | None
    store_phone: str | None


AUDIO_PREFIX = {"customer": "/api/orders", "store": "/api/staff/orders"}
AUDIO_CACHE = "private, max-age=3600"


def audio_url(message: ChatMessage, viewer: str) -> str | None:
    if message.audio_key is None:
        return None
    return f"{AUDIO_PREFIX[viewer]}/{message.order_id}/messages/{message.id}/audio"


def message_out(message: ChatMessage, viewer: str) -> MessageOut:
    return MessageOut(
        id=message.id,
        sender=message.sender,
        kind=message.kind,
        text=message.body,
        audio_url=audio_url(message, viewer),
        duration_ms=message.audio_duration_ms,
        created_at=message.created_at,
        read=message.read_at is not None,
        mine=message.sender == viewer,
        client_id=message.client_id if message.sender == viewer else None,
    )


def thread_out(thread: ChatThread, viewer: str) -> ThreadOut:
    return ThreadOut(
        messages=[message_out(m, viewer) for m in thread.messages],
        can_send=thread.can_send,
        closed_reason=thread.closed_reason,
        store_phone=thread.store_phone,
    )
