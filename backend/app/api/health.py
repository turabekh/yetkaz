from fastapi import APIRouter
from pydantic import BaseModel

from app.version import app_version

router = APIRouter()


class HealthOut(BaseModel):
    status: str
    version: str


@router.get("/api/health", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok", version=app_version())
