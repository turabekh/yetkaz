from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.tenancy.context import http_request


class HttpRequestMarkerMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        with http_request():
            await self.app(scope, receive, send)
