import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from app.api.catalog.router import ProductCardOut, card_fields
from app.api.deps import Consoles, Search, require_roles
from app.core.accounts.entities import AccessClaims, Role
from app.core.catalog.customer_search import (
    SEARCH_DEFAULT_LIMIT,
    SEARCH_MAX_LIMIT,
    CustomerSearch,
)
from app.core.catalog.storefront import ProductCard
from app.core.voice.entities import VoiceRequest
from app.core.voice.operator import (
    ConsoleConfig,
    OperatorConsole,
    OperatorLine,
    QueueRow,
    unknown_count,
)

router = APIRouter(prefix="/api/staff/voice", tags=["staff"])

VOICE_ROLES = frozenset({Role.OPERATOR, Role.OWNER, Role.ADMIN})
VoiceClaims = Annotated[AccessClaims, require_roles(VOICE_ROLES)]
MAX_QTY = Decimal("1000000")
STAFF_SEARCH_PREFIX = "voice-operator-search:"


class CustomerOut(BaseModel):
    first_name: str | None
    phone: str | None


class ConfigOut(BaseModel):
    sound: bool
    attention_minutes: int
    claim_minutes: int


class QueueItemOut(BaseModel):
    id: str
    customer: CustomerOut
    new_customer: bool
    kind: Literal["voice", "text"]
    channel: str
    duration_seconds: int | None
    reason: str | None
    unknown_count: int
    line_count: int
    created_at: datetime
    claimed_by: str | None


class QueueOut(BaseModel):
    items: list[QueueItemOut]
    count: int
    version: str
    server_now: datetime
    config: ConfigOut


class VersionOut(BaseModel):
    version: str
    count: int


class OperatorLineIn(BaseModel):
    phrase: str | None = Field(default=None, max_length=200)
    product_id: UUID
    qty: Decimal = Field(gt=0, le=MAX_QTY, max_digits=12, decimal_places=3, allow_inf_nan=False)


class LinesIn(BaseModel):
    lines: list[OperatorLineIn] = Field(max_length=200)


class SendIn(BaseModel):
    lines: list[OperatorLineIn] | None = Field(default=None, max_length=200)


class DismissIn(BaseModel):
    reason: Literal["spam", "duplicate", "unclear", "called_customer"]


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ClaimIn(BaseModel):
    takeover: bool = False


class OperatorLineOut(BaseModel):
    phrase: str | None
    product_id: str
    qty: str
    name_uz: str | None
    name_ru: str | None
    unit: str | None
    step: str | None
    is_weighed: bool | None
    price: int | None
    availability: str


class FixOut(BaseModel):
    phrase: str | None
    product_id: str
    from_product_id: str | None


class DetailOut(BaseModel):
    id: str
    status: str
    kind: Literal["voice", "text"]
    channel: str
    duration_seconds: int | None
    created_at: datetime
    transcript: str | None
    language: str | None
    transcript_confidence: str | None
    reason: str | None
    lines: list[dict]
    operator_lines: list[OperatorLineOut] | None
    fixes: list[FixOut]
    audio_url: str | None
    audio_deleted_at: datetime | None = None
    customer: CustomerOut
    new_customer: bool
    claimed_by: str | None
    claimed_by_me: bool
    claimed_at: datetime | None
    server_now: datetime


class SendOut(BaseModel):
    proposal_id: str | None
    already_sent: bool
    status: Literal["proposed", "already_sent"]


class SearchItemsOut(BaseModel):
    items: list[ProductCardOut]
    query: str


def kind_of(row: QueueRow) -> Literal["voice", "text"]:
    return "text" if row.request.kind == "text" else "voice"


def line_count(request: VoiceRequest) -> int:
    parsed = request.parsed or {}
    return len(parsed.get("lines") or parsed.get("items") or [])


def customer_out(row: QueueRow) -> CustomerOut:
    return CustomerOut(
        first_name=row.customer_name,
        phone=row.customer_phone,
    )


def queue_item(row: QueueRow) -> QueueItemOut:
    request = row.request
    return QueueItemOut(
        id=request.id,
        customer=customer_out(row),
        new_customer=row.previous_orders == 0,
        kind=kind_of(row),
        channel=request.channel,
        duration_seconds=request.duration_seconds,
        reason=request.error,
        unknown_count=unknown_count(request),
        line_count=line_count(request),
        created_at=request.created_at,
        claimed_by=row.operator_name if request.operator_id else None,
    )


def config_out(config: ConsoleConfig) -> ConfigOut:
    return ConfigOut(
        sound=config.sound,
        attention_minutes=config.attention_minutes,
        claim_minutes=config.claim_minutes,
    )


def operator_line_out(line: dict, cards: dict[str, ProductCard]) -> OperatorLineOut:
    card = cards.get(str(line["product_id"]))
    product = card.product if card else None
    return OperatorLineOut(
        phrase=line.get("phrase"),
        product_id=str(line["product_id"]),
        qty=str(line["qty"]),
        name_uz=product.name_uz if product else None,
        name_ru=product.name_ru if product else None,
        unit=product.unit.value if product else None,
        step=str(product.step) if product else None,
        is_weighed=product.is_weighed if product else None,
        price=product.price if product else None,
        availability=card.availability.value if card else "out",
    )


def detail_out(
    row: QueueRow, actor_id: str, now: datetime, cards: dict[str, ProductCard]
) -> DetailOut:
    request = row.request
    parsed = request.parsed or {}
    operator_lines = parsed.get("operator_lines")
    return DetailOut(
        id=request.id,
        status=request.status.value,
        kind=kind_of(row),
        channel=request.channel,
        duration_seconds=request.duration_seconds,
        created_at=request.created_at,
        transcript=request.transcript,
        language=request.transcript_language,
        transcript_confidence=confidence_text(parsed.get("transcript_confidence")),
        reason=request.error,
        lines=list(parsed.get("lines") or []),
        operator_lines=(
            None
            if operator_lines is None
            else [operator_line_out(x, cards) for x in operator_lines]
        ),
        fixes=[FixOut(**x) for x in parsed.get("fixes") or []],
        audio_url=f"/api/staff/voice/requests/{request.id}/audio" if request.audio_key else None,
        audio_deleted_at=request.audio_deleted_at,
        customer=customer_out(row),
        new_customer=row.previous_orders == 0,
        claimed_by=row.operator_name if request.operator_id else None,
        claimed_by_me=request.operator_id == actor_id,
        claimed_at=row.claimed_at,
        server_now=now,
    )


def confidence_text(value: object) -> str | None:
    return None if value is None else str(value)


async def respond(
    row: QueueRow, claims: AccessClaims, consoles: OperatorConsole, search: CustomerSearch
) -> DetailOut:
    ids = [str(x["product_id"]) for x in (row.request.parsed or {}).get("operator_lines") or []]
    cards = await search.staff_cards(claims.store_id, ids) if ids else {}
    return detail_out(row, claims.user_id, consoles.clock.now(), cards)


@router.get("/queue", response_model=QueueOut)
async def get_queue(claims: VoiceClaims, consoles: Consoles) -> QueueOut:
    rows = await consoles.queue(claims.store_id)
    version, _ = await consoles.version(claims.store_id)
    return QueueOut(
        items=[queue_item(r) for r in rows],
        count=len(rows),
        version=version,
        server_now=consoles.clock.now(),
        config=config_out(await consoles.config(claims.store_id)),
    )


@router.get("/queue/version", response_model=VersionOut)
async def get_queue_version(claims: VoiceClaims, consoles: Consoles) -> VersionOut:
    version, count = await consoles.version(claims.store_id)
    return VersionOut(version=version, count=count)


@router.get("/requests/{request_id}", response_model=DetailOut)
async def get_request(
    request_id: UUID, claims: VoiceClaims, consoles: Consoles, search: Search
) -> DetailOut:
    row = await consoles.detail(claims.store_id, str(request_id))
    return await respond(row, claims, consoles, search)


AUDIO_HEADERS = {
    "Accept-Ranges": "bytes",
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
}
RANGE_PATTERN = re.compile(r"^bytes=(\d*)-(\d*)$")


def byte_range(header: str, size: int) -> tuple[int, int] | None:
    match = RANGE_PATTERN.match(header.strip())
    if match is None or match.group(1) == match.group(2) == "":
        raise ValueError(header)
    first, last = match.group(1), match.group(2)
    if first == "":
        length = int(last)
        if length == 0:
            return None
        return max(0, size - length), size - 1
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start >= size or (last and int(last) < start):
        return None
    return start, end


@router.get("/requests/{request_id}/audio")
async def get_audio(
    request_id: UUID, claims: VoiceClaims, consoles: Consoles, request: Request
) -> Response:
    data, mime = await consoles.audio_file(claims.store_id, str(request_id))
    size = len(data)
    header = request.headers.get("range")
    if header is None:
        return Response(content=data, media_type=mime, headers=AUDIO_HEADERS)
    try:
        bounds = byte_range(header, size)
    except ValueError:
        return Response(content=data, media_type=mime, headers=AUDIO_HEADERS)
    if bounds is None:
        return Response(
            status_code=416, headers={**AUDIO_HEADERS, "Content-Range": f"bytes */{size}"}
        )
    start, end = bounds
    return Response(
        content=data[start : end + 1],
        status_code=206,
        media_type=mime,
        headers={**AUDIO_HEADERS, "Content-Range": f"bytes {start}-{end}/{size}"},
    )


@router.post("/requests/{request_id}/claim", response_model=DetailOut)
async def claim_request(
    request_id: UUID,
    claims: VoiceClaims,
    consoles: Consoles,
    search: Search,
    body: ClaimIn | None = None,
) -> DetailOut:
    takeover = body.takeover if body else False
    row = await consoles.claim(claims.store_id, claims.user_id, str(request_id), takeover)
    return await respond(row, claims, consoles, search)


@router.post("/requests/{request_id}/release", response_model=DetailOut)
async def release_request(
    request_id: UUID, claims: VoiceClaims, consoles: Consoles, search: Search
) -> DetailOut:
    row = await consoles.release(claims.store_id, claims.user_id, str(request_id))
    return await respond(row, claims, consoles, search)


def operator_lines(lines: list[OperatorLineIn]) -> list[OperatorLine]:
    return [OperatorLine(x.phrase, str(x.product_id), x.qty) for x in lines]


@router.put("/requests/{request_id}/lines", response_model=DetailOut)
async def put_lines(
    request_id: UUID, body: LinesIn, claims: VoiceClaims, consoles: Consoles, search: Search
) -> DetailOut:
    row = await consoles.save_lines(
        claims.store_id, claims.user_id, str(request_id), operator_lines(body.lines)
    )
    return await respond(row, claims, consoles, search)


@router.post("/requests/{request_id}/send", response_model=SendOut)
async def send_request(
    request_id: UUID, claims: VoiceClaims, consoles: Consoles, body: SendIn | None = None
) -> SendOut:
    lines = operator_lines(body.lines) if body and body.lines is not None else None
    result = await consoles.send(claims.store_id, claims.user_id, str(request_id), lines)
    return SendOut(
        proposal_id=result.proposal.id if result.proposal else None,
        already_sent=result.already_sent,
        status="already_sent" if result.already_sent else "proposed",
    )


@router.post("/requests/{request_id}/dismiss", response_model=DetailOut)
async def dismiss_request(
    request_id: UUID, body: DismissIn, claims: VoiceClaims, consoles: Consoles, search: Search
) -> DetailOut:
    row = await consoles.dismiss(claims.store_id, claims.user_id, str(request_id), body.reason)
    return await respond(row, claims, consoles, search)


@router.post("/requests/{request_id}/reply", response_model=DetailOut)
async def reply_request(
    request_id: UUID, body: ReplyIn, claims: VoiceClaims, consoles: Consoles, search: Search
) -> DetailOut:
    row = await consoles.reply(claims.store_id, claims.user_id, str(request_id), body.text)
    return await respond(row, claims, consoles, search)


@router.get("/products", response_model=SearchItemsOut)
async def search_products(
    claims: VoiceClaims,
    search: Search,
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=SEARCH_MAX_LIMIT)] = SEARCH_DEFAULT_LIMIT,
) -> SearchItemsOut:
    found = await search.staff_search(
        claims.store_id, q, limit, f"{STAFF_SEARCH_PREFIX}{claims.user_id}"
    )
    return SearchItemsOut(
        items=[ProductCardOut(**card_fields(c)) for c in found.items], query=found.query
    )
