from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CartDelivery, CurrentClaims, DeliveryZones, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims, Role
from app.core.delivery.errors import DeliveryCustomersOnly
from app.core.delivery.quotes import CartDelivery as CartDeliveryResult
from app.core.delivery.zones import (
    MONEY_MAX,
    NAME_MAX,
    RADIUS_MAX,
    DeliveryZone,
    ZoneInput,
    effective_free_from,
)
from app.core.orders.cart import CartOwner

admin_router = APIRouter(prefix="/api/admin/delivery-zones", tags=["admin"])
cart_router = APIRouter(prefix="/api/cart", tags=["cart"])
public_router = APIRouter(prefix="/api/public", tags=["public"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
CUSTOMER_ONLY = frozenset({Role.CUSTOMER})
Name = Annotated[str, Field(min_length=1, max_length=NAME_MAX * 2)]
Lat = Annotated[Decimal, Field(ge=-90, le=90, allow_inf_nan=False, max_digits=12)]
Lng = Annotated[Decimal, Field(ge=-180, le=180, allow_inf_nan=False, max_digits=12)]
Radius = Annotated[Decimal, Field(gt=0, le=RADIUS_MAX, allow_inf_nan=False, max_digits=8)]
Money = Annotated[int, Field(ge=0, le=MONEY_MAX, strict=True)]


class ZoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    centre_lat: Lat
    centre_lng: Lng
    radius_km: Radius
    fee: Money
    free_from: Money | None = None
    active: bool = True
    yandex_only: bool = False


class ZonePatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    centre_lat: Lat | None = None
    centre_lng: Lng | None = None
    radius_km: Radius | None = None
    fee: Money | None = None
    free_from: Money | None = None
    active: bool | None = None
    yandex_only: bool | None = None


class ZoneOut(BaseModel):
    id: str
    name: str
    centre_lat: str
    centre_lng: str
    radius_km: str
    fee: int
    free_from: int | None
    active: bool
    yandex_only: bool


class ZoneListOut(BaseModel):
    items: list[ZoneOut]


class PublicZoneOut(BaseModel):
    id: str
    name: str
    centre_lat: str
    centre_lng: str
    radius_km: str
    fee: int
    free_from: int | None


class PublicZoneListOut(BaseModel):
    items: list[PublicZoneOut]


class ZoneRefOut(BaseModel):
    id: str
    name: str


class CartDeliveryOut(BaseModel):
    deliverable: bool
    address_id: str
    subtotal: int
    code: str | None = None
    zone: ZoneRefOut | None = None
    fee: int | None = None
    free_from: int | None = None
    free: bool | None = None
    distance_km: str | None = None
    total: int | None = None
    requires_prepayment: bool | None = None


def zone_out(zone: DeliveryZone) -> ZoneOut:
    return ZoneOut(
        id=zone.id,
        name=zone.name,
        centre_lat=str(zone.centre_lat),
        centre_lng=str(zone.centre_lng),
        radius_km=str(zone.radius_km),
        fee=zone.fee,
        free_from=zone.free_from,
        active=zone.active,
        yandex_only=zone.yandex_only,
    )


def cart_delivery_out(result: CartDeliveryResult) -> CartDeliveryOut:
    quote = result.quote
    if quote is None:
        return CartDeliveryOut(
            deliverable=False,
            address_id=result.address.id,
            subtotal=result.subtotal,
            code=result.outside_code,
        )
    return CartDeliveryOut(
        deliverable=True,
        address_id=result.address.id,
        subtotal=result.subtotal,
        zone=ZoneRefOut(id=quote.zone.id, name=quote.zone.name),
        fee=quote.fee,
        free_from=quote.free_from,
        free=quote.free,
        distance_km=str(quote.distance_km),
        total=result.total,
        requires_prepayment=result.requires_prepayment,
    )


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@admin_router.get("", response_model=ZoneListOut)
async def list_zones(claims: AdminClaims, zones: DeliveryZones) -> ZoneListOut:
    return ZoneListOut(items=[zone_out(z) for z in await zones.all_zones(claims.store_id)])


@admin_router.post("", response_model=ZoneOut, status_code=201)
async def create_zone(body: ZoneIn, claims: AdminClaims, zones: DeliveryZones) -> ZoneOut:
    data = ZoneInput(
        body.name,
        body.centre_lat,
        body.centre_lng,
        body.radius_km,
        body.fee,
        body.free_from,
        body.active,
        body.yandex_only,
    )
    return zone_out(await zones.create(claims.store_id, data))


@admin_router.patch("/{zone_id}", response_model=ZoneOut)
async def update_zone(
    zone_id: UUID, body: ZonePatchIn, claims: AdminClaims, zones: DeliveryZones
) -> ZoneOut:
    changes = body.model_dump(exclude_unset=True)
    return zone_out(await zones.update(claims.store_id, str(zone_id), changes))


@admin_router.delete("/{zone_id}", status_code=204)
async def delete_zone(zone_id: UUID, claims: AdminClaims, zones: DeliveryZones) -> Response:
    await zones.delete(claims.store_id, str(zone_id))
    return Response(status_code=204)


@cart_router.get("/delivery", response_model=CartDeliveryOut)
async def cart_delivery(
    request: Request,
    response: Response,
    claims: CurrentClaims,
    delivery: CartDelivery,
    address_id: UUID | None = None,
) -> CartDeliveryOut:
    no_store(response)
    if not claims.has_any(CUSTOMER_ONLY):
        raise DeliveryCustomersOnly()
    ip = request.client.host if request.client else None
    owner = CartOwner(user_id=claims.user_id, ip=ip, impersonator_id=claims.impersonator_id)
    result = await delivery.for_cart(owner, str(address_id) if address_id else None)
    return cart_delivery_out(result)


@public_router.get("/delivery-zones", response_model=PublicZoneListOut)
async def public_zones(delivery: CartDelivery) -> PublicZoneListOut:
    zones, global_free_from = await delivery.public_zones()
    return PublicZoneListOut(
        items=[
            PublicZoneOut(
                id=z.id,
                name=z.name,
                centre_lat=str(z.centre_lat),
                centre_lng=str(z.centre_lng),
                radius_km=str(z.radius_km),
                fee=z.fee,
                free_from=effective_free_from(z, global_free_from),
            )
            for z in zones
        ]
    )
