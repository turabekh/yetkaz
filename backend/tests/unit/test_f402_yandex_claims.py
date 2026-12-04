from datetime import timedelta

import httpx
import pytest

from app.core.delivery.yandex_api import (
    DELIVERED,
    FAILED_AFTER_PICKUP,
    FAILED_BEFORE_PICKUP,
    NEEDS_ACCEPT,
    PENDING,
    PICKED_UP,
    YandexItem,
    YandexOrder,
    YandexPoint,
    YandexRejected,
    YandexUnavailable,
    map_status,
    money_to_som,
)
from app.infra.yandex.claims import HttpYandexClaims
from app.infra.yandex.fake_server import FakeYandexServer

STORE = YandexPoint(40.78, 72.34, "Andijon, Store", "Store", "+998900000001", email="s@x.uz")
HOME = YandexPoint(40.79, 72.35, "Andijon, Home 5", "Ali", "+998900000002", comment="Gate 2")

STATUS_CASES = [
    ("new", False, PENDING),
    ("ready_for_approval", False, NEEDS_ACCEPT),
    ("performer_found", False, PENDING),
    ("pickup_arrived", False, PENDING),
    ("pickuped", False, PICKED_UP),
    ("delivery_arrived", True, PICKED_UP),
    ("ready_for_delivery_confirmation", True, PICKED_UP),
    ("delivered", True, DELIVERED),
    ("delivered_finish", True, DELIVERED),
    ("returning", True, FAILED_AFTER_PICKUP),
    ("returned_finish", True, FAILED_AFTER_PICKUP),
    ("cancelled_with_items_on_hands", True, FAILED_AFTER_PICKUP),
    ("cancelled_by_taxi", False, FAILED_BEFORE_PICKUP),
    ("performer_not_found", False, FAILED_BEFORE_PICKUP),
    ("estimating_failed", False, FAILED_BEFORE_PICKUP),
    ("failed", False, FAILED_BEFORE_PICKUP),
    ("cancelled", False, FAILED_BEFORE_PICKUP),
    ("something_new", False, PENDING),
]


@pytest.mark.parametrize(("status", "picked", "expected"), STATUS_CASES)
def test_yandex_statuses_map_to_our_delivery_outcomes(status, picked, expected):
    assert map_status(status, picked) == expected


@pytest.mark.parametrize(
    ("raw", "som"),
    [
        ("12.50", 13),
        ("15000", 15000),
        ("0", 0),
        (None, None),
        ("NaN", None),
        ("-1", None),
        (True, None),
        ("x", None),
    ],
)
def test_yandex_money_strings_round_up_to_whole_som(raw, som):
    assert money_to_som(raw) == som


def client_for(server: FakeYandexServer, token: str = "test-token") -> HttpYandexClaims:
    transport = httpx.ASGITransport(app=server.app())
    return HttpYandexClaims(httpx.AsyncClient(transport=transport), "https://b2b.test/", token)


def order(request_id: str = "d-1") -> YandexOrder:
    return YandexOrder(request_id, STORE, HOME, [YandexItem("Order 7", 1, 52000)])


async def test_estimate_sends_lon_lat_points_and_returns_whole_som():
    server = FakeYandexServer()
    result = await client_for(server).estimate(STORE, HOME, "courier")
    assert (result.price, result.distance_meters, result.eta_minutes) == (15001, 3200, 25)
    op, _, body, headers = server.requests[-1]
    assert op == "check-price"
    assert headers["authorization"] == "Bearer test-token"
    assert headers["accept-language"] == "ru"
    assert body["route_points"][0]["coordinates"] == [72.34, 40.78]
    assert body["requirements"] == {"taxi_class": "courier"}


async def test_create_is_idempotent_by_request_id_and_uses_documented_shape():
    server = FakeYandexServer()
    claims = client_for(server)
    first = await claims.create(order())
    again = await claims.create(order())
    assert first.id == again.id
    assert len(server.claims) == 1
    op, params, body, _ = server.requests[-1]
    assert op == "claims/create"
    assert params == {"request_id": "d-1"}
    assert body["items"][0]["droppof_point"] == 2
    assert body["items"][0]["cost_value"] == "52000"
    source, dest = body["route_points"]
    assert source["type"] == "source"
    assert source["contact"]["email"] == "s@x.uz"
    assert dest["address"] == {
        "fullname": "Andijon, Home 5",
        "coordinates": [72.35, 40.79],
        "comment": "Gate 2",
    }
    assert body["client_requirements"] == {"taxi_class": "courier"}


async def test_accept_with_current_version_then_old_version_is_rejected():
    server = FakeYandexServer()
    claims = client_for(server)
    claim = await claims.create(order())
    accepted = await claims.accept(claim.id, claim.version)
    assert accepted.status == "accepted"
    with pytest.raises(YandexRejected) as error:
        await claims.accept(claim.id, claim.version)
    assert error.value.fields == {"yandex_code": "old_version"}


async def test_offer_expires_ten_minutes_after_ready_for_approval():
    server = FakeYandexServer()
    claims = client_for(server)
    claim = await claims.create(order())
    server.now += timedelta(minutes=11)
    info = await claims.info(claim.id)
    assert info.status == "failed"
    assert map_status(info.status, False) == FAILED_BEFORE_PICKUP


async def test_info_reads_price_courier_and_sharing_link():
    server = FakeYandexServer(sharing_link="https://go.yandex/route/abc")
    claims = client_for(server)
    claim = await claims.create(order())
    server.set_status(claim.id, "pickuped")
    info = await claims.info(claim.id)
    assert (info.status, info.price, info.courier_name) == ("pickuped", 15001, "Sam")
    assert info.sharing_url == "https://go.yandex/route/abc"


@pytest.mark.parametrize(
    ("status", "state", "final"),
    [("accepted", "free", "cancelled"), ("performer_found", "paid", "cancelled_with_payment")],
)
async def test_cancel_uses_state_from_cancel_info(status, state, final):
    server = FakeYandexServer()
    claims = client_for(server)
    claim = await claims.create(order())
    server.set_status(claim.id, status)
    info = await claims.cancel_info(claim.id)
    assert info.state == state
    current = await claims.info(claim.id)
    done = await claims.cancel(claim.id, current.version, info.state)
    assert done.status == final


async def test_cancel_after_pickup_is_unavailable_and_refused():
    server = FakeYandexServer()
    claims = client_for(server)
    claim = await claims.create(order())
    server.set_status(claim.id, "pickuped")
    assert (await claims.cancel_info(claim.id)).state == "unavailable"
    with pytest.raises(YandexRejected) as error:
        await claims.cancel(claim.id, 2, "free")
    assert error.value.fields == {"yandex_code": "free_cancel_is_unavailable"}


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_throttling_and_server_errors_are_retryable(status):
    server = FakeYandexServer(fail_next=[(status, {"code": "x", "message": "y"})])
    with pytest.raises(YandexUnavailable):
        await client_for(server).estimate(STORE, HOME, "courier")


async def test_bad_token_and_unknown_claim_are_rejected_with_code():
    server = FakeYandexServer()
    with pytest.raises(YandexRejected) as bad:
        await client_for(server, token="wrong").info("claim-1")
    assert bad.value.fields == {"yandex_code": "unauthorized"}
    with pytest.raises(YandexRejected) as missing:
        await client_for(server).info("claim-404")
    assert missing.value.fields == {"yandex_code": "not_found"}


async def test_timeouts_and_unreadable_bodies_are_retryable():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    slow = HttpYandexClaims(
        httpx.AsyncClient(transport=httpx.MockTransport(timeout)), "https://b2b.test", "t"
    )
    with pytest.raises(YandexUnavailable):
        await slow.info("c")
    garbage = HttpYandexClaims(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<"))),
        "https://b2b.test",
        "t",
    )
    with pytest.raises(YandexUnavailable):
        await garbage.info("c")
