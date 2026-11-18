from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.api.catalog.router import PhotoOut, photo_out
from app.api.deps import ACCESS_COOKIE, Cart, OptionalClaims
from app.core.accounts.entities import AccessClaims, Role
from app.core.accounts.errors import SessionExpired
from app.core.orders.cart import (
    GUEST_COOKIE_DAYS,
    QTY_PLACES,
    CartLine,
    CartOwner,
    CartResult,
    CartView,
)
from app.core.orders.errors import CartCustomersOnly

router = APIRouter(prefix="/api/cart", tags=["cart"])

GUEST_COOKIE = "cart_guest"
GUEST_COOKIE_PATH = "/api"
GUEST_COOKIE_MAX_AGE = GUEST_COOKIE_DAYS * 24 * 60 * 60
MAX_QTY = Decimal("999999999.999")
CART_OWNER_HEADER = "X-Cart-Owner"
CUSTOMER_OWNER = "customer"
CUSTOMER_ONLY = frozenset({Role.CUSTOMER})


class QtyIn(BaseModel):
    qty: Annotated[Decimal, Field(ge=0, le=MAX_QTY, allow_inf_nan=False)]


class CartLineOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    step: str
    is_weighed: bool
    price: int
    qty: str
    line_total: int
    availability: str
    photo: PhotoOut | None
    flag: str | None
    max_qty: str


class CartOut(BaseModel):
    lines: list[CartLineOut]
    count: int
    subtotal: int
    unavailable_count: int


def line_out(line: CartLine) -> CartLineOut:
    product = line.product
    return CartLineOut(
        product_id=product.id,
        name_uz=product.name_uz,
        name_ru=product.name_ru,
        unit=product.unit.value,
        step=str(product.step),
        is_weighed=product.is_weighed,
        price=product.price,
        qty=str(line.qty),
        line_total=line.line_total,
        availability=line.availability.value,
        photo=photo_out(line.photo) if line.photo else None,
        flag=line.flag,
        max_qty=str(line.max_qty.quantize(QTY_PLACES)),
    )


def cart_out(view: CartView) -> CartOut:
    return CartOut(
        lines=[line_out(line) for line in view.lines],
        count=view.count,
        subtotal=view.subtotal,
        unavailable_count=view.unavailable_count,
    )


def cart_owner(request: Request, claims: AccessClaims | None) -> CartOwner:
    ip = request.client.host if request.client else None
    if claims is None:
        if request.cookies.get(ACCESS_COOKIE):
            raise SessionExpired()
        if request.headers.get(CART_OWNER_HEADER, "").lower() == CUSTOMER_OWNER:
            raise SessionExpired()
        return CartOwner(guest_token=request.cookies.get(GUEST_COOKIE), ip=ip)
    if not claims.has_any(CUSTOMER_ONLY):
        raise CartCustomersOnly()
    return CartOwner(user_id=claims.user_id, ip=ip, impersonator_id=claims.impersonator_id)


def set_guest_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        GUEST_COOKIE,
        token,
        max_age=GUEST_COOKIE_MAX_AGE,
        path=GUEST_COOKIE_PATH,
        httponly=True,
        secure=request.app.state.secure_cookies,
        samesite="lax",
    )


def clear_guest_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(
        GUEST_COOKIE,
        path=GUEST_COOKIE_PATH,
        httponly=True,
        secure=request.app.state.secure_cookies,
        samesite="lax",
    )


def written(request: Request, response: Response, result: CartResult) -> CartOut:
    response.headers["Cache-Control"] = "no-store"
    if result.new_guest_token:
        set_guest_cookie(request, response, result.new_guest_token)
    return cart_out(result.view)


@router.get("", response_model=CartOut)
async def get_cart(
    request: Request, response: Response, claims: OptionalClaims, cart: Cart
) -> CartOut:
    view = await cart.get(cart_owner(request, claims))
    response.headers["Cache-Control"] = "no-store"
    return cart_out(view)


@router.put("/items/{product_id}", response_model=CartOut)
async def set_item(
    product_id: UUID,
    body: QtyIn,
    request: Request,
    response: Response,
    claims: OptionalClaims,
    cart: Cart,
) -> CartOut:
    owner = cart_owner(request, claims)
    result = await cart.set_qty(owner, str(product_id), body.qty)
    return written(request, response, result)


@router.delete("/items/{product_id}", response_model=CartOut)
async def remove_item(
    product_id: UUID, request: Request, response: Response, claims: OptionalClaims, cart: Cart
) -> CartOut:
    result = await cart.remove(cart_owner(request, claims), str(product_id))
    return written(request, response, result)


@router.delete("", response_model=CartOut)
async def clear_cart(
    request: Request, response: Response, claims: OptionalClaims, cart: Cart
) -> CartOut:
    result = await cart.clear(cart_owner(request, claims))
    return written(request, response, result)


async def merge_guest_cart(request: Request, response: Response, cart: Cart, user_id: str) -> None:
    token = request.cookies.get(GUEST_COOKIE)
    if not token:
        return
    await cart.merge_guest_into(user_id, token)
    clear_guest_cookie(request, response)
