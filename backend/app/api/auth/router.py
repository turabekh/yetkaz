from datetime import datetime

from fastapi import APIRouter, Request, Response, status

from app.api.auth.schemas import (
    CustomerLoginIn,
    CustomerRegisterIn,
    ImpersonatorOut,
    LoginIn,
    MeOut,
    ProfileIn,
    TelegramLinkCodeOut,
    TelegramPublicOut,
    TelegramWebAppIn,
)
from app.api.cart.router import merge_guest_cart
from app.api.deps import (
    ACCESS_COOKIE,
    IMPERSONATION_COOKIE,
    REFRESH_COOKIE,
    Auth,
    Cart,
    CurrentClaims,
    NotImpersonating,
    RequestStore,
    TelegramLink,
    clear_impersonation,
    require_roles,
)
from app.core.accounts.entities import STAFF_ROLES, Session, User

ACCESS_PATH = "/api"
REFRESH_PATH = "/api/auth"

router = APIRouter(prefix="/api/auth", tags=["auth"])
public_router = APIRouter(prefix="/api/public", tags=["public"])


def me_out(user: User, impersonator: User | None = None) -> MeOut:
    return MeOut(
        id=user.id,
        store_id=user.store_id,
        username=user.username,
        phone=user.phone,
        full_name=user.full_name,
        roles=[str(role) for role in user.roles],
        locale=user.locale,
        impersonator=ImpersonatorOut(id=impersonator.id, username=impersonator.username)
        if impersonator
        else None,
        telegram_linked=user.telegram_id is not None,
    )


def max_age(expires_at: datetime, now: datetime) -> int:
    return max(int((expires_at - now).total_seconds()), 0)


def set_session_cookies(request: Request, response: Response, session: Session) -> None:
    now = request.app.state.clock.now()
    secure = request.app.state.secure_cookies
    response.set_cookie(
        ACCESS_COOKIE,
        session.access_token,
        max_age=max_age(session.access_expires_at, now),
        path=ACCESS_PATH,
        httponly=True,
        secure=secure,
        samesite="lax",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        session.refresh_token,
        max_age=max_age(session.refresh_expires_at, now),
        path=REFRESH_PATH,
        httponly=True,
        secure=secure,
        samesite="lax",
    )


def clear_session_cookies(request: Request, response: Response) -> None:
    secure = request.app.state.secure_cookies
    cookies = (
        (ACCESS_COOKIE, ACCESS_PATH),
        (REFRESH_COOKIE, REFRESH_PATH),
        (IMPERSONATION_COOKIE, ACCESS_PATH),
    )
    for name, path in cookies:
        response.delete_cookie(name, path=path, httponly=True, secure=secure, samesite="lax")


@router.post("/login", response_model=MeOut)
async def login(
    body: LoginIn, request: Request, response: Response, auth: Auth, store: RequestStore
) -> MeOut:
    ip = request.client.host if request.client else None
    session = await auth.login(body.username, body.password, ip, store_id=store)
    clear_impersonation(request)
    set_session_cookies(request, response, session)
    return me_out(session.user)


@router.post("/refresh", response_model=MeOut)
async def refresh(request: Request, response: Response, auth: Auth, store: RequestStore) -> MeOut:
    session = await auth.refresh(request.cookies.get(REFRESH_COOKIE), store_id=store)
    set_session_cookies(request, response, session)
    return me_out(session.user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, auth: Auth) -> None:
    await auth.logout(request.cookies.get(REFRESH_COOKIE))
    clear_session_cookies(request, response)


@router.get("/me", response_model=MeOut)
async def me(claims: CurrentClaims, auth: Auth) -> MeOut:
    user = await auth.me(claims.user_id)
    impersonator = await auth.me(claims.impersonator_id) if claims.impersonator_id else None
    return me_out(user, impersonator)


@router.post("/customer/register", response_model=MeOut, status_code=status.HTTP_201_CREATED)
async def register_customer(
    body: CustomerRegisterIn,
    request: Request,
    response: Response,
    auth: Auth,
    cart: Cart,
    store: RequestStore,
) -> MeOut:
    ip = request.client.host if request.client else None
    session = await auth.register_customer(
        body.phone, body.password, body.full_name, body.locale, ip, store_id=store
    )
    clear_impersonation(request)
    set_session_cookies(request, response, session)
    await merge_guest_cart(request, response, cart, session.user.id)
    return me_out(session.user)


@router.post("/customer/login", response_model=MeOut)
async def login_customer(
    body: CustomerLoginIn,
    request: Request,
    response: Response,
    auth: Auth,
    cart: Cart,
    store: RequestStore,
) -> MeOut:
    ip = request.client.host if request.client else None
    session = await auth.login_customer(body.phone, body.password, ip, store_id=store)
    clear_impersonation(request)
    set_session_cookies(request, response, session)
    await merge_guest_cart(request, response, cart, session.user.id)
    return me_out(session.user)


@router.patch("/me/profile", response_model=MeOut, dependencies=[NotImpersonating])
async def update_profile(body: ProfileIn, claims: CurrentClaims, auth: Auth) -> MeOut:
    user = await auth.update_profile(claims.user_id, body.full_name, body.locale)
    return me_out(user)


@router.post("/telegram-webapp", response_model=MeOut)
async def signin_telegram(
    body: TelegramWebAppIn,
    request: Request,
    response: Response,
    auth: Auth,
    cart: Cart,
    store: RequestStore,
) -> MeOut:
    ip = request.client.host if request.client else None
    session = await auth.signin_telegram(body.init_data, ip, store_id=store)
    clear_impersonation(request)
    set_session_cookies(request, response, session)
    await merge_guest_cart(request, response, cart, session.user.id)
    return me_out(session.user)


@router.post(
    "/me/telegram/link-code",
    response_model=TelegramLinkCodeOut,
    dependencies=[NotImpersonating, require_roles(STAFF_ROLES)],
)
async def issue_telegram_link_code(
    claims: CurrentClaims, links: TelegramLink
) -> TelegramLinkCodeOut:
    issued = await links.issue_code(claims.user_id)
    return TelegramLinkCodeOut(
        code=issued.code, expires_at=issued.expires_at, deep_link=issued.deep_link
    )


@router.delete(
    "/me/telegram",
    response_model=MeOut,
    dependencies=[NotImpersonating, require_roles(STAFF_ROLES)],
)
async def unlink_telegram(claims: CurrentClaims, links: TelegramLink) -> MeOut:
    return me_out(await links.unlink(claims.user_id))


@public_router.get("/telegram", response_model=TelegramPublicOut)
async def telegram_public(auth: Auth, store: RequestStore) -> TelegramPublicOut:
    info = await auth.telegram_public(store_id=store)
    return TelegramPublicOut(bot_username=info.bot_username, webapp_enabled=info.webapp_enabled)
