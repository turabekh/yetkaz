from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from app.api.deps import Addresses, CurrentClaims, Maps
from app.core.accounts.addresses import (
    COORD_PLACES,
    HOUSE_MAX,
    LABEL_MAX,
    LANDMARK_MAX,
    STREET_MAX,
    Address,
    AddressActor,
    AddressInput,
)
from app.core.accounts.entities import AccessClaims, Role
from app.core.accounts.errors import AddressCustomersOnly

router = APIRouter(prefix="/api/me/addresses", tags=["addresses"])
public_router = APIRouter(prefix="/api/public", tags=["public"])

CUSTOMER_ONLY = frozenset({Role.CUSTOMER})
PHONE_MAX = 40
Lat = Annotated[Decimal, Field(ge=-90, le=90, allow_inf_nan=False, max_digits=12)]
Lng = Annotated[Decimal, Field(ge=-180, le=180, allow_inf_nan=False, max_digits=12)]


class AddressIn(BaseModel):
    lat: Lat
    lng: Lng
    landmark: Annotated[str, Field(max_length=LANDMARK_MAX * 2)]
    phone: Annotated[str | None, Field(max_length=PHONE_MAX)] = None
    label: Annotated[str | None, Field(max_length=LABEL_MAX * 2)] = None
    street: Annotated[str | None, Field(max_length=STREET_MAX * 2)] = None
    house: Annotated[str | None, Field(max_length=HOUSE_MAX * 2)] = None


class AddressPatchIn(BaseModel):
    lat: Lat | None = None
    lng: Lng | None = None
    landmark: Annotated[str | None, Field(max_length=LANDMARK_MAX * 2)] = None
    phone: Annotated[str | None, Field(max_length=PHONE_MAX)] = None
    label: Annotated[str | None, Field(max_length=LABEL_MAX * 2)] = None
    street: Annotated[str | None, Field(max_length=STREET_MAX * 2)] = None
    house: Annotated[str | None, Field(max_length=HOUSE_MAX * 2)] = None


class AddressOut(BaseModel):
    id: str
    label: str | None
    lat: str
    lng: str
    landmark: str
    street: str | None
    house: str | None
    phone: str
    is_default: bool


class AddressListOut(BaseModel):
    items: list[AddressOut]


class MapsOut(BaseModel):
    tile_url: str
    attribution: str
    center_lat: str
    center_lng: str


def address_out(address: Address) -> AddressOut:
    return AddressOut(
        id=address.id,
        label=address.label,
        lat=str(address.lat.quantize(COORD_PLACES)),
        lng=str(address.lng.quantize(COORD_PLACES)),
        landmark=address.landmark,
        street=address.street,
        house=address.house,
        phone=address.phone,
        is_default=address.is_default,
    )


def actor(claims: AccessClaims) -> AddressActor:
    if not claims.has_any(CUSTOMER_ONLY):
        raise AddressCustomersOnly()
    return AddressActor(claims.user_id, claims.impersonator_id)


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("", response_model=AddressListOut)
async def list_addresses(
    claims: CurrentClaims, addresses: Addresses, response: Response
) -> AddressListOut:
    no_store(response)
    return AddressListOut(items=[address_out(a) for a in await addresses.list(actor(claims))])


@router.post("", response_model=AddressOut, status_code=status.HTTP_201_CREATED)
async def create_address(
    body: AddressIn, claims: CurrentClaims, addresses: Addresses, response: Response
) -> AddressOut:
    no_store(response)
    data = AddressInput(
        body.lat, body.lng, body.landmark, body.phone, body.label, body.street, body.house
    )
    return address_out(await addresses.create(actor(claims), data))


@router.patch("/{address_id}", response_model=AddressOut)
async def update_address(
    address_id: UUID,
    body: AddressPatchIn,
    claims: CurrentClaims,
    addresses: Addresses,
    response: Response,
) -> AddressOut:
    no_store(response)
    changes = body.model_dump(exclude_unset=True)
    return address_out(await addresses.update(actor(claims), str(address_id), changes))


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_address(address_id: UUID, claims: CurrentClaims, addresses: Addresses) -> None:
    await addresses.delete(actor(claims), str(address_id))


@router.post("/{address_id}/default", response_model=AddressOut)
async def set_default_address(
    address_id: UUID, claims: CurrentClaims, addresses: Addresses, response: Response
) -> AddressOut:
    no_store(response)
    return address_out(await addresses.set_default(actor(claims), str(address_id)))


@public_router.get("/maps", response_model=MapsOut)
async def maps_public(maps: Maps) -> MapsOut:
    info = await maps.public()
    return MapsOut(
        tile_url=info.tile_url,
        attribution=info.attribution,
        center_lat=str(info.center_lat),
        center_lng=str(info.center_lng),
    )
