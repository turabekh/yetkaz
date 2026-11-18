from datetime import datetime

from fastapi import APIRouter, Request, Response, status

from app.api.auth.schemas import (
    CustomerLoginIn,
    CustomerRegisterIn,
    ImpersonatorOut,
    LoginIn,
    MeOut,
    ProfileIn,
)
from app.api.deps import (
    ACCESS_COOKIE,
    IMPERSONATION_COOKIE,
    REFRESH_COOKIE,
    Auth,
    CurrentClaims,
    NotImpersonating,
    clear_impersonation,
)
from app.core.accounts.entities import Session, User

ACCESS_PATH = "/api"
REFRESH_PATH = "/api/auth"

router = APIRouter(prefix="/api/auth", tags=["auth"])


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
async def login(body: LoginIn, request: Request, response: Response, auth: Auth) -> MeOut:
    ip = request.client.host if request.client else None
    session = await auth.login(body.username, body.password, ip)
    clear_impersonation(request)
    set_session_cookies(request, response, session)
    return me_out(session.user)


@router.post("/refresh", response_model=MeOut)
async def refresh(request: Request, response: Response, auth: Auth) -> MeOut:
    session = await auth.refresh(request.cookies.get(REFRESH_COOKIE))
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
    body: CustomerRegisterIn, request: Request, response: Response, auth: Auth
) -> MeOut:
    ip = request.client.host if request.client else None
    session = await auth.register_customer(
        body.phone, body.password, body.full_name, body.locale, ip
    )
    clear_impersonation(request)
    set_session_cookies(request, response, session)
    return me_out(session.user)


@router.post("/customer/login", response_model=MeOut)
async def login_customer(
    body: CustomerLoginIn, request: Request, response: Response, auth: Auth
) -> MeOut:
    ip = request.client.host if request.client else None
    session = await auth.login_customer(body.phone, body.password, ip)
    clear_impersonation(request)
    set_session_cookies(request, response, session)
    return me_out(session.user)


@router.patch("/me/profile", response_model=MeOut, dependencies=[NotImpersonating])
async def update_profile(body: ProfileIn, claims: CurrentClaims, auth: Auth) -> MeOut:
    user = await auth.update_profile(claims.user_id, body.full_name, body.locale)
    return me_out(user)
