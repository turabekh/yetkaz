from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Header, Query, Request, Response, UploadFile
from pydantic import BaseModel

from app.api.deps import CurrentClaims, DbSession
from app.core.accounts.entities import AccessClaims, Role
from app.core.orders.errors import OrderCustomersOnly, OrderImpersonationBlocked
from app.core.voice.app_intake import AppRequestView, AppUpload, AppVoiceService
from app.core.voice.proposals import ProposalService, ProposalView

router = APIRouter(prefix="/api/voice", tags=["voice"])

CUSTOMER_ONLY = frozenset({Role.CUSTOMER})
Locale = Literal["uz", "ru"]


class CreatedOut(BaseModel):
    id: str
    status: str


class ChoiceOut(BaseModel):
    product_id: str
    name: str
    price: int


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
    unresolved: int
    unknown: int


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


def app_voice(request: Request, session: object) -> AppVoiceService:
    return request.app.state.app_voice(session)


def proposals(request: Request, session: object) -> ProposalService:
    return request.app.state.proposal_service(session)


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
                choices=[ChoiceOut(product_id=p, name=n, price=c) for p, n, c in line.choices],
            )
            for line in view.lines
        ],
        subtotal=view.subtotal,
        delivery_fee=view.delivery_fee,
        total=view.total,
        address_needed=view.address_needed,
        can_add=view.status == "open" and resolved,
        unresolved=view.unresolved,
        unknown=view.unknown,
    )


def request_out(found: AppRequestView) -> RequestOut:
    request = found.request
    return RequestOut(
        id=request.id,
        status=request.status.value,
        reason=request.error if request.status.value == "needs_operator" else None,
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
    service = app_voice(request, session)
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
    found = await app_voice(request, session).current(owner.store_id, owner.user_id, locale)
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
    found = await app_voice(request, session).show(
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
    service = proposals(request, session)
    chosen = await service.choose(
        owner.store_id, owner.user_id, str(proposal_id), body.line_id, str(body.product_id)
    )
    return proposal_out(await service.render(chosen, locale))


@router.post("/proposals/{proposal_id}/to-cart")
async def to_cart(
    request: Request, session: DbSession, claims: CurrentClaims, proposal_id: UUID
) -> ToCartOut:
    owner = acting_customer(claims)
    result = await proposals(request, session).edit(owner.store_id, owner.user_id, str(proposal_id))
    return ToCartOut(added=result.added, skipped=result.skipped)
