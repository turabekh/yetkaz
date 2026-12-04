import logging
from dataclasses import dataclass

import httpx

from app.core.delivery.yandex_api import (
    YandexCancelInfo,
    YandexClaim,
    YandexEstimate,
    YandexOrder,
    YandexPoint,
    YandexRejected,
    YandexUnavailable,
    money_to_som,
)

log = logging.getLogger("app.yandex")
PREFIX = "/b2b/cargo/integration/v2/"


def _int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value == value and abs(value) < 2**53:
        return round(value)
    return None


def _claim(body: dict) -> YandexClaim:
    claim_id = body.get("id")
    status = body.get("status")
    version = _int(body.get("version"))
    if not isinstance(claim_id, str) or not isinstance(status, str) or version is None:
        raise YandexUnavailable(message="Yandex returned an unreadable claim.")
    pricing = body.get("pricing") if isinstance(body.get("pricing"), dict) else {}
    offer = pricing.get("offer") if isinstance(pricing.get("offer"), dict) else {}
    price = money_to_som(pricing.get("final_price") or offer.get("price"))
    sharing = None
    for point in body.get("route_points") or []:
        if isinstance(point, dict) and isinstance(point.get("sharing_link"), str):
            sharing = point["sharing_link"]
            break
    performer = body.get("performer_info") if isinstance(body.get("performer_info"), dict) else {}
    name = performer.get("courier_name")
    return YandexClaim(
        claim_id, status, version, price, sharing, name if isinstance(name, str) else None
    )


def _coords(point: YandexPoint) -> list[float]:
    return [point.lng, point.lat]


@dataclass
class HttpYandexClaims:
    client: httpx.AsyncClient
    base_url: str
    token: str

    async def _post(self, op: str, params: dict | None = None, body: dict | None = None) -> dict:
        url = self.base_url.rstrip("/") + PREFIX + op
        headers = {"Authorization": f"Bearer {self.token}", "Accept-Language": "ru"}
        try:
            response = await self.client.post(url, params=params, json=body or {}, headers=headers)
        except httpx.TimeoutException:
            log.warning("yandex timed out", extra={"op": op})
            raise YandexUnavailable(message="Yandex timed out.") from None
        except httpx.HTTPError:
            log.warning("yandex unreachable", extra={"op": op})
            raise YandexUnavailable(message="Yandex could not be reached.") from None
        status = response.status_code
        try:
            data = response.json()
        except ValueError:
            data = None
        if status >= 400:
            code = data.get("code") if isinstance(data, dict) else None
            log.warning("yandex refused", extra={"op": op, "status": status, "code": code})
            if status == 429 or status >= 500:
                raise YandexUnavailable(message=f"Yandex returned {status}.")
            raise YandexRejected(
                message=f"Yandex returned {status}.",
                fields={"yandex_code": str(code or status)[:64]},
            )
        if not isinstance(data, dict):
            raise YandexUnavailable(message="Yandex returned an unreadable response.")
        return data

    async def estimate(
        self, source: YandexPoint, destination: YandexPoint, taxi_class: str
    ) -> YandexEstimate:
        body = {
            "route_points": [
                {"id": 1, "coordinates": _coords(source), "fullname": source.address},
                {"id": 2, "coordinates": _coords(destination), "fullname": destination.address},
            ],
            "items": [{"quantity": 1, "pickup_point": 1, "dropoff_point": 2}],
            "requirements": {"taxi_class": taxi_class},
        }
        data = await self._post("check-price", body=body)
        price = money_to_som(data.get("price"))
        if price is None:
            raise YandexUnavailable(message="Yandex returned no price.")
        rules = data.get("currency_rules") if isinstance(data.get("currency_rules"), dict) else {}
        return YandexEstimate(
            price,
            str(rules.get("code") or ""),
            _int(data.get("distance_meters")),
            _int(data.get("eta")),
        )

    async def create(self, order: YandexOrder) -> YandexClaim:
        def point(p: YandexPoint, pid: int, kind: str) -> dict:
            contact = {"name": p.name, "phone": p.phone}
            if p.email:
                contact["email"] = p.email
            address = {"fullname": p.address, "coordinates": _coords(p)}
            if p.comment:
                address["comment"] = p.comment
            return {
                "point_id": pid,
                "visit_order": pid,
                "type": kind,
                "contact": contact,
                "address": address,
            }

        body = {
            "items": [
                {
                    "title": item.title,
                    "quantity": item.quantity,
                    "cost_value": str(item.cost),
                    "cost_currency": order.currency,
                    "pickup_point": 1,
                    "droppof_point": 2,
                }
                for item in order.items
            ],
            "route_points": [
                point(order.source, 1, "source"),
                point(order.destination, 2, "destination"),
            ],
            "client_requirements": {"taxi_class": order.taxi_class},
            "emergency_contact": {"name": order.source.name, "phone": order.source.phone},
            "skip_client_notify": False,
        }
        if order.comment:
            body["comment"] = order.comment
        return _claim(
            await self._post("claims/create", params={"request_id": order.request_id}, body=body)
        )

    async def info(self, claim_id: str) -> YandexClaim:
        return _claim(await self._post("claims/info", params={"claim_id": claim_id}))

    async def accept(self, claim_id: str, version: int) -> YandexClaim:
        return _claim(
            await self._post(
                "claims/accept", params={"claim_id": claim_id}, body={"version": version}
            )
        )

    async def cancel_info(self, claim_id: str) -> YandexCancelInfo:
        data = await self._post("claims/cancel-info", params={"claim_id": claim_id})
        state = data.get("cancel_state")
        if state not in ("free", "paid", "unavailable"):
            raise YandexUnavailable(message="Yandex returned an unknown cancel state.")
        return YandexCancelInfo(state, money_to_som(data.get("price")))

    async def cancel(self, claim_id: str, version: int, state: str) -> YandexClaim:
        return _claim(
            await self._post(
                "claims/cancel",
                params={"claim_id": claim_id},
                body={"version": version, "cancel_state": state},
            )
        )
