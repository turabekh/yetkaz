from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import install_error_handlers
from app.api.health import router as health_router
from app.infra.db.engine import build_engine, build_session_factory, unit_of_work_factory
from app.settings import get_settings
from app.version import app_version


def create_app(database_url: str | None = None) -> FastAPI:
    engine = build_engine(database_url or get_settings().database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    application = FastAPI(title="Yetkaz", version=app_version(), lifespan=lifespan)
    application.state.engine = engine
    application.state.unit_of_work = unit_of_work_factory(build_session_factory(engine))
    install_error_handlers(application)
    application.include_router(health_router)
    return application


app = create_app()
