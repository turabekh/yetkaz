import secrets
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from app.api.deps import Audit, DbSession, Flags, NotImpersonating, Settings, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.dev.entities import DevHealth, DevSummary
from app.core.dev.errors import DevPageUnavailable
from app.core.dev.service import DevService
from app.core.flags.service import FlagsService
from app.core.orders.payment_due import amount_due
from app.core.payments.click_config import click_config
from app.core.payments.errors import ClickUnavailable, PaymeUnavailable
from app.core.payments.payme_config import payme_config
from app.infra.click.fake import ClickSimulator
from app.infra.payme.fake import PaymeSimulator
from app.settings import INSECURE_ENVS

router = APIRouter(prefix="/api/admin/dev", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
DEV_ENV = "dev"


class AvailabilityOut(BaseModel):
    available: bool


async def is_available(request: Request, claims: AccessClaims, flags: FlagsService) -> bool:
    if request.app.state.app_env == DEV_ENV:
        return True
    return await flags.is_on("admin.dev_page", claims.store_id)


async def require_available(request: Request, claims: AdminClaims, flags: Flags) -> AccessClaims:
    if not await is_available(request, claims, flags):
        raise DevPageUnavailable()
    return claims


AvailableClaims = Annotated[AccessClaims, Depends(require_available)]


def dev_service(request: Request) -> DevService:
    return request.app.state.dev_service


@router.get("/available", response_model=AvailabilityOut)
async def availability(request: Request, claims: AdminClaims, flags: Flags) -> AvailabilityOut:
    return AvailabilityOut(available=await is_available(request, claims, flags))


@router.get("/summary", response_model=DevSummary)
async def summary(request: Request, claims: AvailableClaims) -> DevSummary:
    return dev_service(request).summary()


@router.get("/health", response_model=DevHealth)
async def health(request: Request, claims: AvailableClaims, session: DbSession) -> DevHealth:
    probe = request.app.state.health_probe(session, claims.store_id)
    return await dev_service(request).health(probe, request.app.state.app_env)


class ClickSimulateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: UUID


class ClickSimulateOut(BaseModel):
    prepare: dict[str, Any]
    complete: dict[str, Any] | None


@router.post("/click/simulate", response_model=ClickSimulateOut, dependencies=[NotImpersonating])
async def simulate_click(
    body: ClickSimulateIn,
    request: Request,
    claims: AvailableClaims,
    session: DbSession,
    settings: Settings,
    audit: Audit,
) -> ClickSimulateOut:
    if request.app.state.app_env not in INSECURE_ENVS:
        raise DevPageUnavailable()
    config = await click_config(settings, claims.store_id)
    if config is None:
        raise ClickUnavailable()
    callbacks = request.app.state.click_callbacks(session)
    order = await callbacks.orders.lock(claims.store_id, str(body.order_id))
    due = amount_due(order.total, order.amount_paid, order.status) if order else 0
    if order is None or due == 0:
        raise ClickUnavailable()
    amount = str(due)
    simulator = ClickSimulator(config.service_id, config.secret_key)
    click_id = simulator.next_click_id() + secrets.randbelow(10**9)
    prepared = await callbacks.prepare(simulator.prepare(click_id, str(order.id), amount))
    completed = None
    if prepared["error"] == 0:
        completed = await callbacks.complete(
            simulator.complete(click_id, str(order.id), amount, prepared["merchant_prepare_id"])
        )
    await audit.record(
        "dev.click_simulated",
        "order",
        str(order.id),
        None,
        {
            "amount": int(amount),
            "prepare_error": prepared["error"],
            "complete_error": completed["error"] if completed else None,
        },
        store_id=claims.store_id,
    )
    return ClickSimulateOut(prepare=prepared, complete=completed)


class PaymeSimulateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: UUID


class PaymeSimulateOut(BaseModel):
    steps: list[dict[str, Any]]


@router.post("/payme/simulate", response_model=PaymeSimulateOut, dependencies=[NotImpersonating])
async def simulate_payme(
    body: PaymeSimulateIn,
    request: Request,
    claims: AvailableClaims,
    session: DbSession,
    settings: Settings,
    flags: Flags,
    audit: Audit,
) -> PaymeSimulateOut:
    if request.app.state.app_env not in INSECURE_ENVS:
        raise DevPageUnavailable()
    config = await payme_config(settings, claims.store_id)
    if config is None or not await flags.is_on("pay.payme", claims.store_id):
        raise PaymeUnavailable()
    callbacks = request.app.state.payme_callbacks(session)
    order = await callbacks.orders.lock(claims.store_id, str(body.order_id))
    due = amount_due(order.total, order.amount_paid, order.status) if order else 0
    if order is None or due == 0:
        raise PaymeUnavailable()
    simulator = PaymeSimulator(config.login, config.secret_key)
    auth = simulator.authorization()
    payme_id = secrets.token_hex(12)
    amount = due * 100
    steps = [await callbacks.handle(simulator.check_perform(str(order.id), amount), auth)]
    if "result" in steps[-1]:
        steps.append(
            await callbacks.handle(simulator.create(payme_id, str(order.id), amount), auth)
        )
    if "result" in steps[-1] and len(steps) == 2:
        steps.append(await callbacks.handle(simulator.perform(payme_id), auth))
    await audit.record(
        "dev.payme_simulated",
        "order",
        str(order.id),
        None,
        {"amount": due, "errors": [s.get("error", {}).get("code") for s in steps]},
        store_id=claims.store_id,
    )
    return PaymeSimulateOut(steps=steps)
