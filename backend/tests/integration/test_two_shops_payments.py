import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text

from app.core.clock import FixedClock
from app.infra.click.fake import ClickSimulator
from app.infra.couriers import yandex_claims_factory
from app.infra.db.models import ClickTransactionRow, PaymentRow, PaymeTransactionRow
from app.infra.payme.fake import PaymeSimulator
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import login
from tests.integration.test_two_shops_orders_api import customer_with_cart, place, two_shops

application = f007.application
client = f007.client
store_id = f007.store_id

NOW = FixedClock(datetime(2026, 12, 5, 10, 0, tzinfo=UTC))
OWNERS = {"a": "zara", "b": "sam"}
CLICK = {"a": ("11111", "click-secret-a-0001"), "b": ("22222", "click-secret-b-0002")}
PAYME = {"a": ("Paycom", "payme-key-a-0001"), "b": ("Paycom", "payme-key-b-0002")}
PAYME_URL = "/api/payme"


@pytest.fixture
def clock() -> FixedClock:
    return NOW


async def store_settings(http, owner, values):
    http.cookies.clear()
    assert (await login(http, owner)).status_code == 200
    answers = {}
    for key, value in values.items():
        put = await http.put(f"/api/admin/settings/{key}", json={"value": value})
        assert put.status_code == 200, put.text
        answers[key] = put
    http.cookies.clear()
    return answers


def keys_of(key):
    service, secret = CLICK[key]
    payme_login, payme_key = PAYME[key]
    return {
        "payments.click_service_id": service,
        "payments.click_secret_key": secret,
        "payments.click_merchant_id": f"77{service}",
        "payments.click_merchant_user_id": f"42{service}",
        "payments.payme_login": payme_login,
        "payments.payme_secret_key": payme_key,
        "payments.payme_merchant_id": f"{service}aaaaaaaaaaaaaaaaaaa",
    }


async def flags_on(application, db_session, store):
    flags = application.state.flags_service(db_session)
    await flags.set("pay.click", True, store)
    await flags.set("pay.payme", True, store)


@pytest.fixture
async def paying(application, db_session, client, client_b, store_id, store_b):
    a, b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    for key, shop in (("a", a), ("b", b)):
        await store_settings(shop["http"], OWNERS[key], keys_of(key))
        await flags_on(application, db_session, shop["store"])
        order = await place(shop, await customer_with_cart(shop))
        shop["order"] = order["id"]
        shop["total"] = order["total"]
        shop["http"].cookies.clear()
        shop["click"] = ClickSimulator(*CLICK[key])
        shop["payme"] = PaymeSimulator(*PAYME[key])
    return a, b


async def pay_by(db_session, shop, method):
    await db_session.execute(
        text("UPDATE orders SET payment_method = :m WHERE id = :i"),
        {"m": method, "i": shop["order"]},
    )


async def paid(db_session, order_id):
    row = await db_session.execute(
        text("SELECT payment_status, amount_paid FROM orders WHERE id = :i"), {"i": order_id}
    )
    return tuple(row.one())


async def rows(db_session, model, store=None):
    query = select(func.count()).select_from(model)
    if store is not None:
        query = query.where(model.store_id == store)
    return await db_session.scalar(query)


async def payments(db_session, store):
    found = await db_session.scalars(select(PaymentRow).where(PaymentRow.store_id == store))
    return [(p.order_id, p.method, p.amount) for p in found]


async def rpc(http, sim, body, authorization=None):
    answer = await http.post(
        PAYME_URL, json=body, headers={"Authorization": authorization or sim.authorization()}
    )
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_click_callbacks_for_b_need_the_secret_of_b_and_record_nothing_for_a(
    paying, db_session, client
):
    a, b = paying
    await pay_by(db_session, a, "click")
    await pay_by(db_session, b, "click")
    sim, total = b["click"], str(b["total"])
    wrong_id = sim.next_click_id()
    wrong = sim.prepare(wrong_id, b["order"], total, secret_key=CLICK["a"][1])
    refused = await client.post("/api/click/prepare", data=wrong)
    assert (refused.status_code, refused.json()["error"]) == (200, -1)
    as_shop_a = a["click"].prepare(wrong_id, b["order"], total)
    assert (await client.post("/api/click/prepare", data=as_shop_a)).json()["error"] < 0
    assert await rows(db_session, ClickTransactionRow, b["store"]) == 0
    click_id = sim.next_click_id()
    prepared = (
        await client.post("/api/click/prepare", data=sim.prepare(click_id, b["order"], total))
    ).json()
    assert prepared["error"] == 0, prepared
    prepare_id = prepared["merchant_prepare_id"]
    bad_complete = sim.complete(click_id, b["order"], total, prepare_id, secret_key=CLICK["a"][1])
    assert (await client.post("/api/click/complete", data=bad_complete)).json()["error"] == -1
    assert (await paid(db_session, b["order"]))[0] != "paid"
    done = await client.post(
        "/api/click/complete", data=sim.complete(click_id, b["order"], total, prepare_id)
    )
    assert done.json()["error"] == 0, done.text
    assert await paid(db_session, b["order"]) == ("paid", b["total"])
    assert await payments(db_session, b["store"]) == [(b["order"], "click", b["total"])]
    assert await rows(db_session, ClickTransactionRow, a["store"]) == 0
    assert await payments(db_session, a["store"]) == []
    assert (await paid(db_session, a["order"]))[0] != "paid"


async def test_click_callback_for_unknown_order_answers_order_not_found_and_writes_no_row(
    paying, db_session, client
):
    _a, b = paying
    before = await rows(db_session, ClickTransactionRow)
    missing = str(uuid.uuid4())
    stranger = ClickSimulator("99999", "nobody-secret")
    unknown = await client.post(
        "/api/click/prepare", data=stranger.prepare(stranger.next_click_id(), missing, "1000")
    )
    assert (unknown.status_code, unknown.json()["error"]) == (200, -5)
    sim = b["click"]
    known = await client.post(
        "/api/click/prepare", data=sim.prepare(sim.next_click_id(), missing, "1000")
    )
    assert (known.status_code, known.json()["error"]) == (200, -5)
    bad_sign = sim.prepare(sim.next_click_id(), missing, "1000", secret_key=CLICK["a"][1])
    assert (await client.post("/api/click/prepare", data=bad_sign)).json()["error"] == -1
    assert await rows(db_session, ClickTransactionRow) == before


async def test_payme_for_order_of_b_needs_credentials_of_b_and_pays_only_b(
    paying, db_session, client
):
    a, b = paying
    await pay_by(db_session, a, "payme")
    await pay_by(db_session, b, "payme")
    sim, amount = b["payme"], b["total"] * 100
    foreign = a["payme"].authorization()
    for body in (sim.check_perform(b["order"], amount), sim.create("f" * 24, b["order"], amount)):
        refused = await rpc(client, sim, body, foreign)
        assert refused["error"]["code"] == -32504, refused
    assert await rows(db_session, PaymeTransactionRow, b["store"]) == 0
    check = await rpc(client, sim, sim.check_perform(b["order"], amount))
    assert check["result"] == {"allow": True}, check
    pid = sim.next_payme_id()
    created = await rpc(client, sim, sim.create(pid, b["order"], amount))
    assert created["result"]["state"] == 1, created
    assert (await rpc(client, sim, sim.perform(pid), foreign))["error"]["code"] == -32504
    assert (await paid(db_session, b["order"]))[0] != "paid"
    performed = await rpc(client, sim, sim.perform(pid))
    assert performed["result"]["state"] == 2, performed
    assert await paid(db_session, b["order"]) == ("paid", b["total"])
    assert await payments(db_session, b["store"]) == [(b["order"], "payme", b["total"])]
    assert await payments(db_session, a["store"]) == []
    assert (await paid(db_session, a["order"]))[0] != "paid"
    assert await rows(db_session, PaymeTransactionRow, a["store"]) == 0


async def test_payme_statement_lists_only_the_transactions_of_the_shop_whose_credentials_ask(
    paying, db_session, client
):
    a, b = paying
    made = {}
    for key, shop in (("a", a), ("b", b)):
        await pay_by(db_session, shop, "payme")
        sim = shop["payme"]
        made[key] = key * 24
        created = await rpc(client, sim, sim.create(made[key], shop["order"], shop["total"] * 100))
        assert created["result"]["state"] == 1, created
    start, end = b["payme"].time - 60_000, b["payme"].time + 60_000
    listed = await rpc(client, b["payme"], b["payme"].statement(start, end))
    assert [t["id"] for t in listed["result"]["transactions"]] == [made["b"]]
    listed_a = await rpc(client, a["payme"], a["payme"].statement(start, end))
    assert [t["id"] for t in listed_a["result"]["transactions"]] == [made["a"]]
    nobody = PaymeSimulator("Paycom", "key-of-no-shop")
    refused = await rpc(client, nobody, nobody.statement(start, end))
    assert refused["error"]["code"] == -32504


async def test_same_payme_transaction_id_is_accepted_in_both_shops_and_pays_its_own_order(
    paying, db_session, client
):
    a, b = paying
    pid = "c" * 24
    for shop in (a, b):
        await pay_by(db_session, shop, "payme")
        sim = shop["payme"]
        created = await rpc(client, sim, sim.create(pid, shop["order"], shop["total"] * 100))
        assert created["result"]["state"] == 1, created
    performed = await rpc(client, b["payme"], b["payme"].perform(pid))
    assert performed["result"]["state"] == 2, performed
    assert await paid(db_session, b["order"]) == ("paid", b["total"])
    assert (await paid(db_session, a["order"]))[0] != "paid"
    performed_a = await rpc(client, a["payme"], a["payme"].perform(pid))
    assert performed_a["result"]["state"] == 2, performed_a
    assert await paid(db_session, a["order"]) == ("paid", a["total"])
    assert await payments(db_session, a["store"]) == [(a["order"], "payme", a["total"])]
    assert await payments(db_session, b["store"]) == [(b["order"], "payme", b["total"])]


async def test_same_click_transaction_id_is_accepted_in_both_shops_and_pays_its_own_order(
    paying, db_session, client
):
    a, b = paying
    click_id = 9_100_000_001
    for shop in (a, b):
        await pay_by(db_session, shop, "click")
        sim, total = shop["click"], str(shop["total"])
        prepared = (
            await client.post(
                "/api/click/prepare", data=sim.prepare(click_id, shop["order"], total)
            )
        ).json()
        assert prepared["error"] == 0, prepared
        done = await client.post(
            "/api/click/complete",
            data=sim.complete(click_id, shop["order"], total, prepared["merchant_prepare_id"]),
        )
        assert done.json()["error"] == 0, done.text
    assert await payments(db_session, a["store"]) == [(a["order"], "click", a["total"])]
    assert await payments(db_session, b["store"]) == [(b["order"], "click", b["total"])]
    assert await rows(db_session, ClickTransactionRow, a["store"]) == 1
    assert await rows(db_session, ClickTransactionRow, b["store"]) == 1


async def test_shop_without_stored_keys_offers_no_online_payment_until_keys_are_stored(
    application, db_session, client, client_b, store_id, store_b
):
    _a, b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    await store_settings(client, "zara", keys_of("a"))
    await flags_on(application, db_session, store_id)
    await flags_on(application, db_session, store_b)
    await customer_with_cart(b)
    before = (await client_b.get("/api/checkout/options")).json()
    assert (before["click_available"], before["payme_available"]) == (False, False)
    assert not {"click", "payme"} & set(before["payment_methods"])
    cookies = dict(client_b.cookies.items())
    await store_settings(client_b, "sam", keys_of("b"))
    for name, value in cookies.items():
        client_b.cookies.set(name, value)
    after = (await client_b.get("/api/checkout/options")).json()
    assert (after["click_available"], after["payme_available"]) == (True, True)
    assert {"click", "payme"} <= set(after["payment_methods"])


def strings(adapter):
    return [value for value in vars(adapter).values() if isinstance(value, str)]


async def test_yandex_adapter_uses_the_token_of_the_shop_and_is_absent_without_one(
    db_session, client, client_b, store_id, store_b
):
    await store_settings(client_b, "sam", {"delivery.yandex_token": "yandex-token-of-b-0002"})
    build = yandex_claims_factory(NOW)
    for_b = await build(db_session, store_b)
    assert for_b is not None
    assert "yandex-token-of-b-0002" in strings(for_b)
    assert await build(db_session, store_id) is None
    await store_settings(client, "zara", {"delivery.yandex_token": "yandex-token-of-a-0001"})
    assert "yandex-token-of-a-0001" in strings(await build(db_session, store_id))
    assert "yandex-token-of-b-0002" in strings(await build(db_session, store_b))


async def test_admin_of_b_never_sees_the_stored_secret_or_hint_of_a(
    client, client_b, store_id, store_b
):
    secret = CLICK["a"][1]
    answers = await store_settings(client, "zara", {"payments.click_secret_key": secret})
    own = answers["payments.click_secret_key"].json()
    assert (own["value"], own["is_set"], own["hint"]) == (None, True, f"…{secret[-4:]}")
    assert secret not in answers["payments.click_secret_key"].text
    assert (await login(client_b, "sam")).status_code == 200
    listed = await client_b.get("/api/admin/settings")
    assert listed.status_code == 200
    assert secret not in listed.text
    assert secret[-4:] not in listed.text
    body = listed.json()
    items = body["items"] if isinstance(body, dict) else body
    [item] = [i for i in items if i["key"] == "payments.click_secret_key"]
    assert (item["value"], item["is_set"], item["hint"]) == (None, False, None)
    assert item["source"] != "shop"
    stored = await store_settings(client_b, "sam", {"payments.click_secret_key": CLICK["b"][1]})
    mine = stored["payments.click_secret_key"].json()
    assert (mine["value"], mine["hint"]) == (None, f"…{CLICK['b'][1][-4:]}")
    assert (await login(client, "zara")).status_code == 200
    assert CLICK["b"][1][-4:] not in (await client.get("/api/admin/settings")).text
