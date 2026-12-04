from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

PREFIX = "/b2b/cargo/integration/v2/"
OFFER_TTL = timedelta(minutes=10)
FREE_CANCEL = frozenset(
    {"new", "estimating", "ready_for_approval", "accepted", "performer_lookup", "performer_draft"}
)
PAID_CANCEL = frozenset({"performer_found", "pickup_arrived"})
FINAL = frozenset(
    {
        "delivered_finish",
        "returned_finish",
        "cancelled",
        "cancelled_with_payment",
        "cancelled_by_taxi",
        "failed",
        "estimating_failed",
        "performer_not_found",
    }
)


@dataclass
class FakeClaim:
    id: str
    request_id: str
    status: str
    version: int
    body: dict
    ready_at: datetime | None = None
    sharing_link: str | None = None


@dataclass
class FakeYandexServer:
    token: str = "test-token"
    price: str = "15000.40"
    sharing_link: str | None = None
    claims: dict[str, FakeClaim] = field(default_factory=dict)
    requests: list[tuple[str, dict, dict, dict]] = field(default_factory=list)
    fail_next: list[tuple[int, dict]] = field(default_factory=list)
    now: datetime = field(default_factory=lambda: datetime(2026, 12, 4, 9, tzinfo=UTC))

    def set_status(self, claim_id: str, status: str) -> None:
        claim = self.claims[claim_id]
        claim.status = status
        claim.version += 1
        if status == "ready_for_approval":
            claim.ready_at = self.now

    def by_request(self, request_id: str) -> FakeClaim | None:
        return next((c for c in self.claims.values() if c.request_id == request_id), None)

    def _out(self, claim: FakeClaim) -> dict:
        expired = claim.ready_at is not None and self.now - claim.ready_at > OFFER_TTL
        if claim.status == "ready_for_approval" and expired:
            claim.status = "failed"
            claim.version += 1
        points = [{"id": 1}, {"id": 2}]
        if claim.sharing_link:
            points[1]["sharing_link"] = claim.sharing_link
        return {
            "id": claim.id,
            "status": claim.status,
            "version": claim.version,
            "updated_ts": self.now.isoformat(),
            "pricing": {"offer": {"price": self.price}, "currency": "UZS"},
            "performer_info": {"courier_name": "Sam"} if claim.status not in FREE_CANCEL else None,
            "route_points": points,
            "error_messages": [],
        }

    def app(self) -> Starlette:
        return Starlette(routes=[Route(PREFIX + "{op:path}", self._handle, methods=["POST"])])

    async def _handle(self, request: Request) -> JSONResponse:
        op = request.path_params["op"]
        params = dict(request.query_params)
        try:
            body = await request.json()
        except ValueError:
            body = {}
        headers = {k.lower(): v for k, v in request.headers.items()}
        self.requests.append((op, params, body, headers))
        if headers.get("authorization") != f"Bearer {self.token}":
            return JSONResponse({"code": "unauthorized", "message": "bad token"}, 401)
        if not headers.get("accept-language"):
            return JSONResponse({"code": "bad_request", "message": "Accept-Language"}, 400)
        if self.fail_next:
            status, payload = self.fail_next.pop(0)
            return JSONResponse(payload, status)
        if op == "check-price":
            return JSONResponse(
                {
                    "price": self.price,
                    "currency_rules": {"code": "UZS"},
                    "distance_meters": 3200,
                    "eta": 25,
                }
            )
        if op == "claims/create":
            request_id = params.get("request_id") or ""
            if not 1 <= len(request_id) <= 128:
                return JSONResponse({"code": "bad_request", "message": "request_id"}, 400)
            claim = self.by_request(request_id)
            if claim is None:
                claim = FakeClaim(
                    f"claim-{len(self.claims) + 1}",
                    request_id,
                    "ready_for_approval",
                    1,
                    body,
                    self.now,
                    self.sharing_link,
                )
                self.claims[claim.id] = claim
            return JSONResponse({"id": claim.id, "status": claim.status, "version": claim.version})
        claim = self.claims.get(params.get("claim_id", ""))
        if claim is None:
            return JSONResponse({"code": "not_found", "message": "claim"}, 404)
        if op == "claims/info":
            return JSONResponse(self._out(claim))
        if op == "claims/accept":
            self._out(claim)
            if body.get("version") != claim.version:
                return JSONResponse({"code": "old_version", "message": "version"}, 409)
            if claim.status == "failed":
                return JSONResponse({"code": "offer_expired", "message": "expired"}, 409)
            if claim.status != "ready_for_approval":
                return JSONResponse({"code": "inappropriate_status", "message": "status"}, 409)
            self.set_status(claim.id, "accepted")
            return JSONResponse({"id": claim.id, "status": claim.status, "version": claim.version})
        if op == "claims/cancel-info":
            return JSONResponse({"cancel_state": self._cancel_state(claim), "price": "0"})
        if op == "claims/cancel":
            state = self._cancel_state(claim)
            if body.get("version") != claim.version:
                return JSONResponse({"code": "old_version", "message": "version"}, 409)
            if state == "unavailable":
                return JSONResponse(
                    {"code": "free_cancel_is_unavailable", "message": "unavailable"}, 409
                )
            if body.get("cancel_state") != state:
                return JSONResponse({"code": "state_mismatch", "message": "state"}, 409)
            self.set_status(claim.id, "cancelled" if state == "free" else "cancelled_with_payment")
            return JSONResponse({"id": claim.id, "status": claim.status, "version": claim.version})
        return JSONResponse({"code": "not_found", "message": "op"}, 404)

    @staticmethod
    def _cancel_state(claim: FakeClaim) -> str:
        if claim.status in FREE_CANCEL:
            return "free"
        if claim.status in PAID_CANCEL:
            return "paid"
        return "unavailable"
