from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, Field

from app.core.errors import Conflict, NotFound
from app.main import create_app
from app.settings import get_settings

SECRET = "password=hunter2 at db:5432"


class ProbeIn(BaseModel):
    name: str = Field(min_length=1)
    qty: int


def mount_probe_routes(application: FastAPI) -> None:
    @application.get("/api/_probe/missing")
    async def missing():
        raise NotFound("product.not_found", "Product not found.")

    @application.get("/api/_probe/conflict")
    async def conflict():
        raise Conflict("stock.insufficient", "Not enough stock.", {"lines.0.qty": "too_much"})

    @application.post("/api/_probe/validate")
    async def validate(body: ProbeIn):
        return {"ok": True}

    @application.get("/api/_probe/teapot")
    async def teapot():
        raise HTTPException(status_code=418)

    @application.get("/api/_probe/http500")
    async def http500():
        raise HTTPException(status_code=503, detail=SECRET)

    @application.get("/api/_probe/forbidden")
    async def forbidden():
        raise HTTPException(status_code=403)

    @application.get("/api/_probe/unauthorized")
    async def unauthorized():
        raise HTTPException(status_code=401)

    @application.get("/api/_probe/explode")
    async def explode():
        raise RuntimeError(SECRET)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    application = create_app(get_settings().test_database_url)
    mount_probe_routes(application)
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            yield http
    finally:
        await application.state.engine.dispose()


async def test_domain_error_maps_to_its_status_with_code_message_and_null_fields(client):
    response = await client.get("/api/_probe/missing")
    assert response.status_code == 404
    assert response.json() == {
        "code": "product.not_found",
        "message": "Product not found.",
        "fields": None,
    }


async def test_domain_error_fields_are_returned_by_path(client):
    response = await client.get("/api/_probe/conflict")
    assert response.status_code == 409
    assert response.json() == {
        "code": "stock.insufficient",
        "message": "Not enough stock.",
        "fields": {"lines.0.qty": "too_much"},
    }


async def test_request_validation_returns_422_with_field_paths_and_error_types(client):
    response = await client.post("/api/_probe/validate", json={"name": "", "qty": "many"})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation.failed"
    assert body["message"]
    assert body["fields"] == {"body.name": "string_too_short", "body.qty": "int_parsing"}


async def test_missing_body_field_is_reported_as_missing(client):
    response = await client.post("/api/_probe/validate", json={"qty": 1})
    assert response.json()["fields"] == {"body.name": "missing"}


async def test_unknown_path_returns_not_found_in_the_error_shape(client):
    response = await client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"code": "not_found", "message": "Not Found", "fields": None}


async def test_wrong_method_returns_http_405_code(client):
    response = await client.delete("/api/health")
    assert response.status_code == 405
    assert response.json()["code"] == "http.405"
    assert response.headers["allow"]


async def test_http_exception_without_detail_uses_http_status_code(client):
    response = await client.get("/api/_probe/teapot")
    assert response.status_code == 418
    assert response.json() == {"code": "http.418", "message": "I'm a Teapot", "fields": None}


async def test_unhandled_error_returns_500_internal_without_leaking_exception_text(client):
    response = await client.get("/api/_probe/explode")
    assert response.status_code == 500
    assert response.json() == {
        "code": "internal",
        "message": "Something went wrong.",
        "fields": None,
    }
    assert "hunter2" not in response.text


async def test_server_http_exception_never_returns_its_detail(client):
    response = await client.get("/api/_probe/http500")
    assert response.status_code == 503
    assert response.json() == {
        "code": "internal",
        "message": "Something went wrong.",
        "fields": None,
    }
    assert "hunter2" not in response.text


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/api/_probe/forbidden", 403, "forbidden"),
        ("/api/_probe/unauthorized", 401, "unauthorized"),
    ],
)
async def test_auth_http_exceptions_use_stable_codes(client, path, status, code):
    response = await client.get(path)
    assert response.status_code == status
    assert response.json()["code"] == code
