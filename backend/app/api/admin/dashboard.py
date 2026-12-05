from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import DashboardSvc, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.reports.dashboard import (
    DashboardMetric,
    DashboardRange,
    DashboardWindow,
    DurationRow,
    InstoreRow,
)

router = APIRouter(prefix="/api/admin/dashboard", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


class WindowOut(BaseModel):
    range: str
    from_: date = Field(serialization_alias="from")
    to: date


class DashboardOut(WindowOut):
    orders: int
    voice_orders: int
    voice_share: int | None
    revenue_online: int
    revenue_instore: int
    revenue_total: int
    avg_pick_seconds: int | None
    pick_count: int
    avg_delivery_seconds: int | None
    delivery_count: int
    stock_low: int
    stock_out: int
    stock_negative: int


class DurationRowOut(BaseModel):
    order_id: str
    number: int
    start: datetime
    end: datetime
    seconds: int
    provider: str | None


class InstoreRowOut(BaseModel):
    kind: str
    id: str
    number: int
    at: datetime
    amount: int
    cashier: str | None


class DrillOut(WindowOut):
    metric: str
    items: list[DurationRowOut | InstoreRowOut]
    count: int
    total_seconds: int | None = None
    avg_seconds: int | None = None
    sales_count: int | None = None
    sales_total: int | None = None
    returns_count: int | None = None
    returns_total: int | None = None
    revenue_instore: int | None = None


def window_fields(w: DashboardWindow) -> dict:
    return {"range": w.range.value, "from_": w.start, "to": w.end}


def duration_out(r: DurationRow) -> DurationRowOut:
    return DurationRowOut(
        order_id=r.order_id,
        number=r.number,
        start=r.start,
        end=r.end,
        seconds=r.seconds,
        provider=r.provider,
    )


def instore_out(r: InstoreRow) -> InstoreRowOut:
    return InstoreRowOut(
        kind=r.kind, id=r.id, number=r.number, at=r.at, amount=r.amount, cashier=r.cashier
    )


@router.get("", response_model=DashboardOut, response_model_by_alias=True)
async def dashboard(
    claims: AdminClaims, service: DashboardSvc, range: DashboardRange = DashboardRange.TODAY
) -> DashboardOut:
    d = await service.dashboard(claims.store_id, range)
    return DashboardOut(
        **window_fields(d.window),
        orders=d.orders,
        voice_orders=d.voice_orders,
        voice_share=d.voice_share,
        revenue_online=d.revenue_online,
        revenue_instore=d.revenue_instore,
        revenue_total=d.revenue_total,
        avg_pick_seconds=d.avg_pick_seconds,
        pick_count=d.pick_count,
        avg_delivery_seconds=d.avg_delivery_seconds,
        delivery_count=d.delivery_count,
        stock_low=d.stock.low,
        stock_out=d.stock.out,
        stock_negative=d.stock.negative,
    )


@router.get("/items", response_model=DrillOut, response_model_by_alias=True)
async def items(
    claims: AdminClaims,
    service: DashboardSvc,
    metric: DashboardMetric,
    range: DashboardRange = DashboardRange.TODAY,
) -> DrillOut:
    if metric is DashboardMetric.INSTORE_SALES:
        i = await service.instore(claims.store_id, range)
        return DrillOut(
            **window_fields(i.window),
            metric=metric.value,
            items=[instore_out(r) for r in i.rows],
            count=i.totals.sales_count + i.totals.returns_count,
            sales_count=i.totals.sales_count,
            sales_total=i.totals.sales_total,
            returns_count=i.totals.returns_count,
            returns_total=i.totals.returns_total,
            revenue_instore=i.revenue_instore,
        )
    d = await service.durations(claims.store_id, metric, range)
    return DrillOut(
        **window_fields(d.window),
        metric=metric.value,
        items=[duration_out(r) for r in d.rows],
        count=d.count,
        total_seconds=d.total_seconds,
        avg_seconds=d.avg_seconds,
    )
