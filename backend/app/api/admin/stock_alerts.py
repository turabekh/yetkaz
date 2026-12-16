from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.deps import AuditCtx, DbSession, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.inventory.alerts import AlertRequests, AlertService, ExpiringItem, LowItem
from app.core.inventory.entities import QTY_PLACES

stock_alerts_router = APIRouter(prefix="/api/admin/stock/alerts", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


async def get_alert_service(
    request: Request, session: DbSession, context: AuditCtx, claims: AdminClaims
) -> AlertService:
    messenger = await request.app.state.messengers.for_store(claims.store_id)
    return request.app.state.alert_service(session, context, messenger)


def get_alert_requests(request: Request, session: DbSession, context: AuditCtx) -> AlertRequests:
    return request.app.state.alert_requests(session, context)


Alerts = Annotated[AlertService, Depends(get_alert_service)]
Requests = Annotated[AlertRequests, Depends(get_alert_requests)]


class RunOut(BaseModel):
    id: str
    generated_at: datetime
    low_count: int
    expiring_count: int


class LowOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    on_hand: str
    available: str
    threshold: str
    status: str


class ExpiringOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    expiry_date: date
    qty: str
    days_left: int


class AlertsOut(BaseModel):
    run: RunOut | None
    low: list[LowOut]
    expiring: list[ExpiringOut]


class QueuedOut(BaseModel):
    queued: bool


def low_out(i: LowItem) -> LowOut:
    return LowOut(
        product_id=i.product_id,
        name_uz=i.name_uz,
        name_ru=i.name_ru,
        unit=i.unit,
        on_hand=str(i.on_hand.quantize(QTY_PLACES)),
        available=str(i.available.quantize(QTY_PLACES)),
        threshold=str(i.threshold.quantize(QTY_PLACES)),
        status=str(i.status),
    )


def expiring_out(i: ExpiringItem) -> ExpiringOut:
    return ExpiringOut(
        product_id=i.product_id,
        name_uz=i.name_uz,
        name_ru=i.name_ru,
        unit=i.unit,
        expiry_date=i.expiry_date,
        qty=str(i.qty.quantize(QTY_PLACES)),
        days_left=i.days_left,
    )


@stock_alerts_router.get("", response_model=AlertsOut)
async def latest_alerts(
    claims: AdminClaims, alerts: Alerts, limit: Annotated[int, Query(ge=1, le=100)] = 10
) -> AlertsOut:
    run = await alerts.latest(claims.store_id)
    if run is None:
        return AlertsOut(run=None, low=[], expiring=[])
    return AlertsOut(
        run=RunOut(
            id=run.id,
            generated_at=run.generated_at,
            low_count=run.low_count,
            expiring_count=run.expiring_count,
        ),
        low=[low_out(i) for i in run.low[:limit]],
        expiring=[expiring_out(i) for i in run.expiring[:limit]],
    )


@stock_alerts_router.post("/run", response_model=QueuedOut, status_code=202)
async def run_alerts(claims: AdminClaims, requests: Requests) -> QueuedOut:
    return QueuedOut(queued=await requests.request_run(claims.store_id))
