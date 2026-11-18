from typing import Annotated
from uuid import UUID

from fastapi import APIRouter

from app.api.admin.schemas import (
    StaffCreateIn,
    StaffListOut,
    StaffOut,
    StaffPasswordIn,
    StaffRolesIn,
)
from app.api.deps import NotImpersonating, Staff, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims, User

router = APIRouter(prefix="/api/admin/staff", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


def staff_out(user: User) -> StaffOut:
    return StaffOut(
        id=user.id,
        username=user.username,
        roles=list(user.roles),
        active=user.active,
        locale=user.locale,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


@router.get("", response_model=StaffListOut)
async def list_staff(claims: AdminClaims, staff: Staff) -> StaffListOut:
    users = await staff.list(claims.store_id, claims.user_id)
    return StaffListOut(items=[staff_out(u) for u in users])


@router.post("", response_model=StaffOut, status_code=201)
async def create_staff(body: StaffCreateIn, claims: AdminClaims, staff: Staff) -> StaffOut:
    user = await staff.create(
        claims.store_id, claims.user_id, body.username, body.password, body.roles, body.locale
    )
    return staff_out(user)


@router.put("/{user_id}/roles", response_model=StaffOut)
async def set_staff_roles(
    user_id: UUID, body: StaffRolesIn, claims: AdminClaims, staff: Staff
) -> StaffOut:
    user = await staff.set_roles(claims.store_id, claims.user_id, str(user_id), body.roles)
    return staff_out(user)


@router.post("/{user_id}/password", response_model=StaffOut, dependencies=[NotImpersonating])
async def reset_staff_password(
    user_id: UUID, body: StaffPasswordIn, claims: AdminClaims, staff: Staff
) -> StaffOut:
    user = await staff.reset_password(claims.store_id, claims.user_id, str(user_id), body.password)
    return staff_out(user)


@router.post("/{user_id}/deactivate", response_model=StaffOut)
async def deactivate_staff(user_id: UUID, claims: AdminClaims, staff: Staff) -> StaffOut:
    return staff_out(await staff.deactivate(claims.store_id, claims.user_id, str(user_id)))


@router.post("/{user_id}/activate", response_model=StaffOut)
async def activate_staff(user_id: UUID, claims: AdminClaims, staff: Staff) -> StaffOut:
    return staff_out(await staff.activate(claims.store_id, claims.user_id, str(user_id)))
