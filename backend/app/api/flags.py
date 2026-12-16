from fastapi import APIRouter

from app.api.admin.schemas import PublicFlagsOut
from app.api.deps import Flags, OptionalRequestStore

router = APIRouter(prefix="/api/flags", tags=["flags"])


@router.get("", response_model=PublicFlagsOut)
async def public_flags(flags: Flags, store: OptionalRequestStore) -> PublicFlagsOut:
    if store is None:
        return PublicFlagsOut(flags=flags.defaults())
    return PublicFlagsOut(flags=await flags.public(store_id=store))
