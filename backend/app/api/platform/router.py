from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from app.api.deps import DbSession
from app.core.jobs.service import worker_status
from app.core.tenancy.platform import (
    PlatformAdminAccount,
    PlatformNotHere,
    PlatformService,
    Shop,
    ShopNotFound,
)
from app.core.tenancy.resolver import normalise_host

PLATFORM_COOKIE = "platform_token"
PLATFORM_PATH = "/api/platform"


def require_platform_host(request: Request) -> None:
    expected = normalise_host(request.app.state.platform_host)
    if expected and normalise_host(request.headers.get("host")) != expected:
        raise PlatformNotHere()


def get_platform_service(request: Request, session: DbSession) -> PlatformService:
    return request.app.state.platform_service(session)


Platform = Annotated[PlatformService, Depends(get_platform_service)]


async def get_platform_admin(request: Request, platform: Platform) -> PlatformAdminAccount:
    return await platform.authenticate(request.cookies.get(PLATFORM_COOKIE))


PlatformAdmin = Annotated[PlatformAdminAccount, Depends(get_platform_admin)]

router = APIRouter(
    prefix=PLATFORM_PATH, tags=["platform"], dependencies=[Depends(require_platform_host)]
)


class PlatformLoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class PlatformMeOut(BaseModel):
    username: str


class ShopDomainOut(BaseModel):
    id: str
    host: str


class ShopCountsOut(BaseModel):
    products: int
    customers: int
    orders_30d: int


class ShopOut(BaseModel):
    id: str
    slug: str
    name: str
    active: bool
    created_at: datetime
    domains: list[ShopDomainOut]
    default_host: str | None
    owner_username: str | None
    counts: ShopCountsOut


class ShopListOut(BaseModel):
    items: list[ShopOut]


class ShopCreateIn(BaseModel):
    slug: str = Field(max_length=64)
    name: str = Field(max_length=200)
    owner_username: str = Field(min_length=1, max_length=64)
    owner_password: str = Field(max_length=256)
    domains: list[Annotated[str, Field(max_length=253)]] | None = Field(default=None, max_length=20)


class ShopUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    active: bool | None = None


class DomainIn(BaseModel):
    host: str = Field(max_length=253)


class OwnerPasswordIn(BaseModel):
    password: str = Field(max_length=256)


def shop_out(shop: Shop) -> ShopOut:
    return ShopOut(
        id=shop.id,
        slug=shop.slug,
        name=shop.name,
        active=shop.active,
        created_at=shop.created_at,
        domains=[ShopDomainOut(id=domain.id, host=domain.host) for domain in shop.domains],
        default_host=shop.default_host,
        owner_username=shop.owner_username,
        counts=ShopCountsOut(
            products=shop.counts.products,
            customers=shop.counts.customers,
            orders_30d=shop.counts.orders_30d,
        ),
    )


def shop_uuid(raw: str) -> str:
    try:
        return str(UUID(raw))
    except ValueError as exc:
        raise ShopNotFound() from exc


@router.post("/auth/login", response_model=PlatformMeOut)
async def login(
    body: PlatformLoginIn, request: Request, response: Response, platform: Platform
) -> PlatformMeOut:
    ip = request.client.host if request.client else None
    session = await platform.login(body.username, body.password, ip)
    now = request.app.state.clock.now()
    response.set_cookie(
        PLATFORM_COOKIE,
        session.token,
        max_age=max(int((session.expires_at - now).total_seconds()), 0),
        path=PLATFORM_PATH,
        httponly=True,
        secure=request.app.state.secure_cookies,
        samesite="lax",
    )
    return PlatformMeOut(username=session.admin.username)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> None:
    response.delete_cookie(
        PLATFORM_COOKIE,
        path=PLATFORM_PATH,
        httponly=True,
        secure=request.app.state.secure_cookies,
        samesite="lax",
    )


@router.get("/me", response_model=PlatformMeOut)
async def me(admin: PlatformAdmin) -> PlatformMeOut:
    return PlatformMeOut(username=admin.username)


@router.get("/shops", response_model=ShopListOut)
async def list_shops(admin: PlatformAdmin, platform: Platform) -> ShopListOut:
    return ShopListOut(items=[shop_out(shop) for shop in await platform.list_shops()])


@router.post("/shops", response_model=ShopOut, status_code=status.HTTP_201_CREATED)
async def create_shop(body: ShopCreateIn, admin: PlatformAdmin, platform: Platform) -> ShopOut:
    shop = await platform.create_shop(
        admin, body.slug, body.name, body.owner_username, body.owner_password, body.domains
    )
    return shop_out(shop)


@router.patch("/shops/{shop_id}", response_model=ShopOut)
async def update_shop(
    shop_id: str, body: ShopUpdateIn, admin: PlatformAdmin, platform: Platform
) -> ShopOut:
    return shop_out(await platform.update_shop(admin, shop_uuid(shop_id), body.name, body.active))


@router.post(
    "/shops/{shop_id}/domains", response_model=ShopOut, status_code=status.HTTP_201_CREATED
)
async def add_domain(
    shop_id: str, body: DomainIn, admin: PlatformAdmin, platform: Platform
) -> ShopOut:
    return shop_out(await platform.add_domain(admin, shop_uuid(shop_id), body.host))


@router.delete("/shops/{shop_id}/domains/{domain_id}", response_model=ShopOut)
async def remove_domain(
    shop_id: str, domain_id: str, admin: PlatformAdmin, platform: Platform
) -> ShopOut:
    return shop_out(await platform.remove_domain(admin, shop_uuid(shop_id), shop_uuid(domain_id)))


@router.post("/shops/{shop_id}/owner-password", status_code=status.HTTP_204_NO_CONTENT)
async def set_owner_password(
    shop_id: str, body: OwnerPasswordIn, admin: PlatformAdmin, platform: Platform
) -> None:
    await platform.set_owner_password(admin, shop_uuid(shop_id), body.password)


class WorkerHealthOut(BaseModel):
    alive: bool
    last_seen: datetime | None


class QueueHealthOut(BaseModel):
    pending: int
    failed: int


class ShopTotalsOut(BaseModel):
    active: int
    inactive: int


class PlatformHealthOut(BaseModel):
    worker: WorkerHealthOut
    queue: QueueHealthOut
    shops: ShopTotalsOut


@router.get("/health", response_model=PlatformHealthOut)
async def health(request: Request, admin: PlatformAdmin, session: DbSession) -> PlatformHealthOut:
    probe = request.app.state.health_probe(session)
    heartbeat = await probe.worker()
    active, inactive = await probe.shop_counts()
    return PlatformHealthOut(
        worker=WorkerHealthOut(
            alive=worker_status(heartbeat, request.app.state.clock.now()) == "ok",
            last_seen=heartbeat.last_seen if heartbeat else None,
        ),
        queue=QueueHealthOut(
            pending=await probe.queue_depth() or 0, failed=await probe.failed_jobs()
        ),
        shops=ShopTotalsOut(active=active, inactive=inactive),
    )
