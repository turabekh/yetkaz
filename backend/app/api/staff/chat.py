from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import BaseModel

from app.api.chat import AUDIO_CACHE, MessageIn, MessageOut, ThreadOut, message_out, thread_out
from app.api.deps import OrderChat, require_roles
from app.core.accounts.entities import AccessClaims, Role
from app.core.orders.chat import CLIENT_ID_MAX, STORE

router = APIRouter(prefix="/api/staff", tags=["staff"])

CHAT_ROLES = frozenset({Role.OWNER, Role.ADMIN, Role.OPERATOR, Role.PICKER, Role.COURIER})
ChatClaims = Annotated[AccessClaims, require_roles(CHAT_ROLES)]


class UnreadOrderOut(BaseModel):
    order_id: str
    order_number: int
    customer_name: str | None
    unread: int
    last_text: str | None
    last_at: datetime


class UnreadOut(BaseModel):
    total: int
    orders: list[UnreadOrderOut]


@router.get("/orders/{order_id}/messages", response_model=ThreadOut)
async def staff_thread(order_id: UUID, claims: ChatClaims, chat: OrderChat) -> ThreadOut:
    return thread_out(await chat.staff_thread(claims.store_id, claims, str(order_id)), STORE)


@router.post("/orders/{order_id}/messages", response_model=MessageOut, status_code=201)
async def staff_send(
    order_id: UUID, payload: MessageIn, claims: ChatClaims, chat: OrderChat
) -> MessageOut:
    sent = await chat.staff_send_text(
        claims.store_id, claims, str(order_id), payload.text, payload.client_id
    )
    return message_out(sent, STORE)


@router.post("/orders/{order_id}/messages/voice", response_model=MessageOut, status_code=201)
async def staff_send_voice(
    order_id: UUID,
    claims: ChatClaims,
    chat: OrderChat,
    audio: Annotated[UploadFile, File()],
    duration_ms: Annotated[int, Form(ge=0, le=3_600_000)],
    client_id: Annotated[str, Form(min_length=1, max_length=CLIENT_ID_MAX)],
) -> MessageOut:
    sent = await chat.staff_send_voice(
        claims.store_id,
        claims,
        str(order_id),
        await audio.read(),
        audio.content_type or "",
        duration_ms,
        client_id,
    )
    return message_out(sent, STORE)


@router.get("/orders/{order_id}/messages/{message_id}/audio")
async def staff_audio(
    order_id: UUID, message_id: UUID, claims: ChatClaims, chat: OrderChat
) -> Response:
    data, mime = await chat.staff_audio(claims.store_id, claims, str(order_id), str(message_id))
    return Response(content=data, media_type=mime, headers={"Cache-Control": AUDIO_CACHE})


@router.get("/chat/unread", response_model=UnreadOut)
async def staff_unread(claims: ChatClaims, chat: OrderChat) -> UnreadOut:
    found = await chat.staff_unread(claims.store_id, claims)
    return UnreadOut(
        total=found.total,
        orders=[
            UnreadOrderOut(
                order_id=o.order_id,
                order_number=o.order_number,
                customer_name=o.customer_name,
                unread=o.unread,
                last_text=o.last_text,
                last_at=o.last_at,
            )
            for o in found.orders
        ],
    )
