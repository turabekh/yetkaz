import tomllib
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.version import app_version

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


async def test_health_returns_ok_status_and_package_version():
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://t"
    ) as client:
        response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": app_version()}


def test_app_version_is_the_pyproject_version():
    declared = tomllib.loads(PYPROJECT.read_text())["project"]["version"]
    assert app_version() == declared
