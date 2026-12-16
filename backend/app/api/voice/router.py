from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Header, Query, Request, Response, UploadFile
from pydantic import BaseModel

from app.api.deps import CurrentClaims, DbSession, bind_store, resolve_request_store
from app.core.accounts.entities import AccessClaims, Role
from app.core.catalog.entities import PhotoSize
from app.core.catalog.photos import photo_url
from app.core.orders.errors import OrderCustomersOnly, OrderImpersonationBlocked
from app.core.voice.app_intake import AppRequestView, AppUpload, AppVoiceService
from app.core.voice.entities import VoiceRequest, VoiceStatus
from app.core.voice.intake import ERROR_STT_REJECTED
from app.core.voice.proposals import ProposalService, ProposalView
from app.core.voice.readback import ReadbackService

router = APIRouter(prefix="/api/voice", tags=["voice"])

REASON_NOT_HEARD = "not_heard"

CUSTOMER_ONLY = frozenset({Role.CUSTOMER})
Locale = Literal["uz", "ru"]


class CreatedOut(BaseModel):
    id: str
    status: str


class PhotoOut(BaseModel):
    thumb_url: str


class ChoiceOut(BaseModel):
    product_id: str
    name: str
    price: int
    photo: PhotoOut | None = None


class LineOut(BaseModel):
    line_id: str
    phrase: str
    status: str
    product_id: str | None
    name: str | None
    qty: str | None
    qty_text: str | None
    unit: str | None
    line_total: int | None
    photo: PhotoOut | None
    choices: list[ChoiceOut]


class ProposalOut(BaseModel):
    id: str
    status: str
    lines: list[LineOut]
    subtotal: int
    delivery_fee: int | None
    total: int | None
    address_needed: bool
    can_add: bool
    can_confirm: bool
    outside_zones: bool
    min_total: int
    below_minimum: bool
    revision: str
    unresolved: int
    unknown: int
    not_found: list[str]


class OperatorMessageOut(BaseModel):
    text: str
    at: datetime


class RequestOut(BaseModel):
    id: str
    status: str
    reason: str | None
    transcript: str | None
    created_at: datetime
    operator_message: OperatorMessageOut | None
    proposal: ProposalOut | None


class ChooseIn(BaseModel):
    line_id: str
    product_id: UUID


class ToCartOut(BaseModel):
    added: int
    skipped: int


class RemoveIn(BaseModel):
    line_id: str


class ConfirmIn(BaseModel):
    expected_total: int
    revision: str | None = None


class ConfirmOut(BaseModel):
    order_id: str
    order_number: int
    total: int


def customer(claims: AccessClaims) -> AccessClaims:
    if not claims.has_any(CUSTOMER_ONLY):
        raise OrderCustomersOnly()
    return claims


def acting_customer(claims: AccessClaims) -> AccessClaims:
    owner = customer(claims)
    if owner.impersonator_id is not None:
        raise OrderImpersonationBlocked()
    return owner


def operator_message(parsed: dict[str, Any] | None) -> OperatorMessageOut | None:
    found = (parsed or {}).get("operator_message")
    if not isinstance(found, dict) or not found.get("text") or not found.get("at"):
        return None
    return OperatorMessageOut(text=str(found["text"]), at=datetime.fromisoformat(found["at"]))


async def app_voice(request: Request, session: object) -> AppVoiceService:
    service = request.app.state.app_voice(session)
    store = await resolve_request_store(request, session)
    bind_store(service.proposals.placement.cart.storefront, store)
    return service


async def proposals(request: Request, session: object) -> ProposalService:
    service = request.app.state.proposal_service(session)
    store = await resolve_request_store(request, session)
    bind_store(service.placement.cart.storefront, store)
    return service


def photo_out(view: ProposalView, product_id: str | None) -> PhotoOut | None:
    photo_id = view.photos.get(product_id or "")
    return PhotoOut(thumb_url=photo_url(photo_id, PhotoSize.THUMB)) if photo_id else None


def proposal_out(view: ProposalView) -> ProposalOut:
    resolved = any(line.status == "sure" for line in view.lines)
    return ProposalOut(
        id=view.proposal_id,
        status=view.status,
        lines=[
            LineOut(
                line_id=line.line_id,
                phrase=line.phrase,
                status=line.status,
                product_id=line.product_id,
                name=line.name,
                qty=None if line.qty is None else str(line.qty),
                qty_text=line.qty_text,
                unit=line.unit,
                line_total=line.line_total,
                photo=photo_out(view, line.product_id),
                choices=[
                    ChoiceOut(product_id=p, name=n, price=c, photo=photo_out(view, p))
                    for p, n, c in line.choices
                ],
            )
            for line in view.lines
        ],
        subtotal=view.subtotal,
        delivery_fee=view.delivery_fee,
        total=view.total,
        address_needed=view.address_needed,
        can_add=view.status == "open" and resolved,
        can_confirm=view.can_confirm and not view.address_needed and view.total is not None,
        outside_zones=view.outside_zones,
        min_total=view.min_total,
        below_minimum=view.below_minimum,
        revision=view.revision,
        unresolved=view.unresolved,
        unknown=view.unknown,
        not_found=[line.phrase for line in view.lines if line.status == "unknown" and line.phrase],
    )


def request_reason(request: VoiceRequest) -> str | None:
    if request.status == VoiceStatus.NEEDS_OPERATOR:
        return request.error
    if request.status == VoiceStatus.DISCARDED and request.error == ERROR_STT_REJECTED:
        return REASON_NOT_HEARD
    return None


def request_out(found: AppRequestView) -> RequestOut:
    request = found.request
    return RequestOut(
        id=request.id,
        status=request.status.value,
        reason=request_reason(request),
        transcript=request.transcript,
        created_at=request.created_at,
        operator_message=operator_message(request.parsed),
        proposal=None if found.proposal is None else proposal_out(found.proposal),
    )


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.post("/requests", status_code=201)
async def create_request(
    request: Request,
    session: DbSession,
    claims: CurrentClaims,
    audio: Annotated[UploadFile, File()],
    duration_ms: Annotated[int, Form(ge=0, le=3_600_000)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> CreatedOut:
    owner = acting_customer(claims)
    service = await app_voice(request, session)
    existing = await service.precheck(owner.store_id, owner.user_id, audio.size, idempotency_key)
    if existing is not None:
        return CreatedOut(id=existing.id, status=existing.status.value)
    data = await audio.read()
    created = await service.submit(
        owner.store_id,
        owner.user_id,
        AppUpload(data, audio.content_type or "", duration_ms, idempotency_key),
    )
    return CreatedOut(id=created.id, status=created.status.value)


@router.get("/requests/current")
async def current_request(
    request: Request,
    response: Response,
    session: DbSession,
    claims: CurrentClaims,
    locale: Annotated[Locale, Query()] = "uz",
) -> RequestOut | None:
    owner = customer(claims)
    no_store(response)
    found = await (await app_voice(request, session)).current(owner.store_id, owner.user_id, locale)
    return None if found is None else request_out(found)


@router.get("/requests/{request_id}")
async def show_request(
    request: Request,
    response: Response,
    session: DbSession,
    claims: CurrentClaims,
    request_id: UUID,
    locale: Annotated[Locale, Query()] = "uz",
) -> RequestOut:
    owner = customer(claims)
    no_store(response)
    found = await (await app_voice(request, session)).show(
        owner.store_id, owner.user_id, str(request_id), locale
    )
    return request_out(found)


@router.post("/proposals/{proposal_id}/choose")
async def choose(
    request: Request,
    session: DbSession,
    claims: CurrentClaims,
    proposal_id: UUID,
    body: ChooseIn,
    locale: Annotated[Locale, Query()] = "uz",
) -> ProposalOut:
    owner = acting_customer(claims)
    service = await proposals(request, session)
    chosen = await service.choose(
        owner.store_id, owner.user_id, str(proposal_id), body.line_id, str(body.product_id)
    )
    return proposal_out(await service.render(chosen, locale))


@router.post("/proposals/{proposal_id}/to-cart")
async def to_cart(
    request: Request, session: DbSession, claims: CurrentClaims, proposal_id: UUID
) -> ToCartOut:
    owner = acting_customer(claims)
    result = await (await proposals(request, session)).edit(
        owner.store_id, owner.user_id, str(proposal_id)
    )
    return ToCartOut(added=result.added, skipped=result.skipped)


@router.post("/proposals/{proposal_id}/remove")
async def remove_line(
    request: Request,
    session: DbSession,
    claims: CurrentClaims,
    proposal_id: UUID,
    body: RemoveIn,
    locale: Annotated[Locale, Query()] = "uz",
) -> ProposalOut:
    owner = acting_customer(claims)
    service = await proposals(request, session)
    changed = await service.remove_line(
        owner.store_id, owner.user_id, str(proposal_id), body.line_id
    )
    return proposal_out(await service.render(changed, locale))


@router.post("/proposals/{proposal_id}/confirm")
async def confirm(
    request: Request,
    session: DbSession,
    claims: CurrentClaims,
    proposal_id: UUID,
    body: ConfirmIn,
) -> ConfirmOut:
    owner = acting_customer(claims)
    result = await (await proposals(request, session)).confirm(
        owner.store_id, owner.user_id, str(proposal_id), body.expected_total, body.revision
    )
    return ConfirmOut(
        order_id=result.order_id, order_number=result.order_number, total=result.total
    )


@router.post("/proposals/{proposal_id}/cancel", status_code=204)
async def cancel(
    request: Request, session: DbSession, claims: CurrentClaims, proposal_id: UUID
) -> Response:
    owner = acting_customer(claims)
    await (await proposals(request, session)).cancel(
        owner.store_id, owner.user_id, str(proposal_id)
    )
    return Response(status_code=204)


@router.post("/proposals/{proposal_id}/operator", status_code=204)
async def ask_operator(
    request: Request, session: DbSession, claims: CurrentClaims, proposal_id: UUID
) -> Response:
    owner = acting_customer(claims)
    await (await proposals(request, session)).to_operator(
        owner.store_id, owner.user_id, str(proposal_id)
    )
    return Response(status_code=204)


@router.get("/proposals/{proposal_id}/speech")
async def speech(
    request: Request,
    session: DbSession,
    claims: CurrentClaims,
    proposal_id: UUID,
    locale: Annotated[Locale, Query()] = "uz",
) -> Response:
    owner = customer(claims)
    service: ReadbackService = request.app.state.readback(session)
    bind_store(
        service.proposals.placement.cart.storefront,
        await resolve_request_store(request, session),
    )
    audio = await service.speech(owner.store_id, owner.user_id, str(proposal_id), locale)
    return Response(
        content=audio.data, media_type=audio.mime, headers={"Cache-Control": "private, no-store"}
    )
