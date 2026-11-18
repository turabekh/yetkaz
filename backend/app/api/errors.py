import logging
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import DomainError

logger = logging.getLogger("app.api.errors")

INTERNAL_CODE = "internal"
INTERNAL_MESSAGE = "Something went wrong."
VALIDATION_CODE = "validation.failed"
VALIDATION_MESSAGE = "Some fields are invalid."
HTTP_CODES = {401: "unauthorized", 403: "forbidden", 404: "not_found"}


def error_body(code: str, message: str, fields: Mapping[str, str] | None = None) -> dict:
    return {"code": code, "message": message, "fields": dict(fields) if fields else None}


def field_path(location: Sequence[Any]) -> str:
    return ".".join(str(part) for part in location)


def validation_fields(errors: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for error in errors:
        fields.setdefault(field_path(error.get("loc", ())), str(error.get("type", "invalid")))
    return fields


def http_code(status: int) -> str:
    return HTTP_CODES.get(status, f"http.{status}")


def http_message(status: int, detail: Any) -> str:
    if isinstance(detail, str) and detail:
        return detail
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return "Error"


async def handle_domain_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    return JSONResponse(error_body(exc.code, exc.message, exc.fields), status_code=exc.status)


async def handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    body = error_body(VALIDATION_CODE, VALIDATION_MESSAGE, validation_fields(exc.errors()))
    return JSONResponse(body, status_code=422)


async def handle_http_exception(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code >= 500:
        body = error_body(INTERNAL_CODE, INTERNAL_MESSAGE)
        return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)
    body = error_body(http_code(exc.status_code), http_message(exc.status_code, exc.detail))
    return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(error_body(INTERNAL_CODE, INTERNAL_MESSAGE), status_code=500)


def install_error_handlers(application: FastAPI) -> None:
    application.add_exception_handler(DomainError, handle_domain_error)
    application.add_exception_handler(RequestValidationError, handle_validation_error)
    application.add_exception_handler(StarletteHTTPException, handle_http_exception)
    application.add_exception_handler(Exception, handle_unexpected_error)
