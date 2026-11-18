import tomllib
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.settings import get_settings
from app.version import app_version

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


async def test_health_returns_ok_status_and_package_version():
    application = create_app(get_settings().test_database_url)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://t"
        ) as client:
            response = await client.get("/api/health")
    finally:
        await application.state.engine.dispose()
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": app_version()}


def test_app_version_is_the_pyproject_version():
    declared = tomllib.loads(PYPROJECT.read_text())["project"]["version"]
    assert app_version() == declared
