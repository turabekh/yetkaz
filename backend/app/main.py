from fastapi import FastAPI

from app.api.health import router as health_router
from app.version import app_version


def create_app() -> FastAPI:
    application = FastAPI(title="Yetkaz", version=app_version())
    application.include_router(health_router)
    return application


app = create_app()
