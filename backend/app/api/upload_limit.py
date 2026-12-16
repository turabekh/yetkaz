import json
import re
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import error_body
from app.core.branding.errors import BrandLogoTooLarge
from app.core.branding.service import MAX_LOGO_BYTES
from app.core.catalog.csv_import import MAX_IMPORT_BYTES
from app.core.catalog.errors import ImportFileTooLarge, ProductPhotoTooLarge
from app.core.catalog.photos import MAX_PHOTO_BYTES
from app.core.errors import DomainError
from app.core.payments.errors import ClickRequestTooLarge, PaymeRequestTooLarge
from app.core.settings.registry import REGISTRY
from app.core.voice.errors import VoiceTooLarge

MULTIPART_OVERHEAD = 64 * 1024
PHOTO_UPLOAD_LIMIT = MAX_PHOTO_BYTES + MULTIPART_OVERHEAD
PHOTO_UPLOAD_PATH = re.compile(r"^/api/admin/products/[^/]+/photos/?$")
IMPORT_UPLOAD_LIMIT = MAX_IMPORT_BYTES + MULTIPART_OVERHEAD
IMPORT_UPLOAD_PATH = re.compile(r"^/api/admin/products/import/?$")
VOICE_UPLOAD_LIMIT = int(REGISTRY["voice.max_bytes"].max or 0) + MULTIPART_OVERHEAD
VOICE_UPLOAD_PATH = re.compile(r"^/api/voice/requests/?$")
CHAT_VOICE_UPLOAD_PATH = re.compile(r"^/api(/staff)?/orders/[^/]+/messages/voice/?$")
CLICK_CALLBACK_LIMIT = 8 * 1024
CLICK_CALLBACK_PATH = re.compile(r"^/api/click/(prepare|complete)/?$")
PAYME_CALLBACK_LIMIT = 16 * 1024
PAYME_CALLBACK_PATH = re.compile(r"^/api/payme/?$")
LOGO_UPLOAD_LIMIT = MAX_LOGO_BYTES + MULTIPART_OVERHEAD
LOGO_UPLOAD_PATH = re.compile(r"^/api/admin/brand/logo/?$")
UPLOAD_RULES: tuple[tuple[re.Pattern[str], int, type[DomainError]], ...] = (
    (PHOTO_UPLOAD_PATH, PHOTO_UPLOAD_LIMIT, ProductPhotoTooLarge),
    (LOGO_UPLOAD_PATH, LOGO_UPLOAD_LIMIT, BrandLogoTooLarge),
    (IMPORT_UPLOAD_PATH, IMPORT_UPLOAD_LIMIT, ImportFileTooLarge),
    (VOICE_UPLOAD_PATH, VOICE_UPLOAD_LIMIT, VoiceTooLarge),
    (CHAT_VOICE_UPLOAD_PATH, VOICE_UPLOAD_LIMIT, VoiceTooLarge),
    (CLICK_CALLBACK_PATH, CLICK_CALLBACK_LIMIT, ClickRequestTooLarge),
    (PAYME_CALLBACK_PATH, PAYME_CALLBACK_LIMIT, PaymeRequestTooLarge),
)


def declared_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", ()):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


async def send_too_large(send: Send, error_type: type[DomainError]) -> None:
    error = error_type()
    body = json.dumps(error_body(error.code, error.message, error.fields)).encode()
    await send(
        {
            "type": "http.response.start",
            "status": error.status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def upload_rule(scope: Scope) -> tuple[int, type[DomainError]] | None:
    if scope["type"] != "http" or scope["method"] != "POST":
        return None
    for path, limit, error_type in UPLOAD_RULES:
        if path.match(scope["path"]):
            return limit, error_type
    return None


class UploadLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        rule = upload_rule(scope)
        if rule is None:
            await self.app(scope, receive, send)
            return
        limit, error_type = rule
        length = declared_length(scope)
        if length is not None and length > limit:
            await send_too_large(send, error_type)
            return
        state: dict[str, Any] = {"received": 0, "exceeded": False, "started": False}

        async def limited_receive() -> Message:
            if state["exceeded"]:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                state["received"] += len(message.get("body", b""))
                if state["received"] > limit:
                    state["exceeded"] = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            if state["exceeded"]:
                return
            if message["type"] == "http.response.start":
                state["started"] = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not state["exceeded"]:
                raise
        if state["exceeded"] and not state["started"]:
            await send_too_large(send, error_type)
