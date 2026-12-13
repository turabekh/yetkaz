from datetime import datetime

from sqlalchemy import func, select, text

from app.core.ids import new_id
from app.infra.db.models import AuditLogRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f012_impersonation_api import user_id, view_as
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f215_packing_api import relogin
from tests.integration.test_f220_operations_api import orders_placed

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

NEW = "/api/staff/orders/new"


async def audit_count(db_session, store_id):
    return await db_session.scalar(
        select(func.count()).select_from(AuditLogRow).where(AuditLogRow.store_id == store_id)
    )


async def set_status(db_session, order_id, status):
    await db_session.execute(
        text("UPDATE orders SET status = :s WHERE id = :i"), {"s": status, "i": order_id}
    )


async def test_picker_operator_admin_and_owner_get_200_with_the_contract_shape(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    for username, roles in (
        ("pick9", ["picker"]),
        ("oper9", ["operator"]),
        ("adm9", ["admin"]),
    ):
        await as_staff(client, db_session, store_id, username, roles)
        response = await client.get(NEW)
        assert response.status_code == 200, (roles, response.text)
        body = response.json()
        assert set(body) == {"count", "orders"}
        assert body["count"] == 1
        assert [set(o) for o in body["orders"]] == [{"id", "number", "created_at"}]
        assert (body["orders"][0]["id"], body["orders"][0]["number"]) == (
            order["id"],
            order["number"],
        )
        assert datetime.fromisoformat(body["orders"][0]["created_at"]).tzinfo is not None
    await relogin(client)
    assert (await client.get(NEW)).status_code == 200


async def test_courier_cashier_and_customer_get_403_and_anonymous_gets_401(
    client, shop, store_id, db_session
):
    _, customer = await orders_placed(client, shop, 1)
    client.cookies.update(customer)
    refused = await client.get(NEW)
    assert refused.status_code == 403
    assert refused.json()["code"] == "auth.forbidden_role"
    for username, roles in (("kur9", ["courier"]), ("cash9", ["cashier"])):
        await as_staff(client, db_session, store_id, username, roles)
        assert (await client.get(NEW)).status_code == 403, roles
    client.cookies.clear()
    anonymous = await client.get(NEW)
    assert anonymous.status_code == 401
    assert "code" in anonymous.json()


async def test_only_confirmed_orders_are_listed_and_counted(client, shop, store_id, db_session):
    placed, _ = await orders_placed(client, shop, 4)
    await set_status(db_session, placed[1]["id"], "picking")
    await set_status(db_session, placed[2]["id"], "cancelled")
    await relogin(client)
    body = (await client.get(NEW)).json()
    assert body["count"] == 2
    assert sorted(o["id"] for o in body["orders"]) == sorted([placed[0]["id"], placed[3]["id"]])


async def test_orders_of_another_store_are_not_listed(client, shop, store_id, db_session):
    placed, _ = await orders_placed(client, shop, 2)
    other = new_id()
    await db_session.execute(
        text(
            "INSERT INTO stores (id, name, slug, created_at, updated_at)"
            " VALUES (:i, 'Ali', :s, now(), now())"
        ),
        {"i": other, "s": f"other-{other}"},
    )
    await db_session.execute(
        text("UPDATE orders SET store_id = :o WHERE id = :i"), {"o": other, "i": placed[0]["id"]}
    )
    await relogin(client)
    body = (await client.get(NEW)).json()
    assert body["count"] == 1
    assert [o["id"] for o in body["orders"]] == [placed[1]["id"]]


async def test_newest_first_by_created_at_with_at_most_20_and_full_count(
    client, shop, store_id, db_session
):
    (first,), _ = await orders_placed(client, shop, 1)
    await db_session.execute(
        text("CREATE TEMP TABLE order_copy ON COMMIT DROP AS SELECT * FROM orders WHERE id = :i"),
        {"i": first["id"]},
    )
    ids = [first["id"]]
    for _ in range(21):
        copied = await db_session.scalar(
            text(
                "UPDATE order_copy SET id = gen_random_uuid(), client_id = gen_random_uuid(),"
                " number = number + 1 RETURNING id"
            )
        )
        await db_session.execute(text("INSERT INTO orders SELECT * FROM order_copy"))
        ids.append(str(copied))
    shuffled = ids[1::2] + ids[0::2]
    for minutes, order_id in enumerate(shuffled):
        await db_session.execute(
            text(
                "UPDATE orders SET created_at = timestamptz '2026-12-13 08:00:00+00'"
                " - make_interval(mins => :m) WHERE id = :i"
            ),
            {"m": minutes, "i": order_id},
        )
    await relogin(client)
    body = (await client.get(NEW)).json()
    assert body["count"] == 22
    assert len(body["orders"]) == 20
    assert [o["id"] for o in body["orders"]] == shuffled[:20]
    stamps = [datetime.fromisoformat(o["created_at"]) for o in body["orders"]]
    assert stamps == sorted(stamps, reverse=True)


async def test_reading_writes_no_audit_row_and_works_while_impersonating_a_picker(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    await f007.add_user(db_session, store_id, "pick8", ["picker"])
    await relogin(client)
    before = await audit_count(db_session, store_id)
    assert (await client.get(NEW)).status_code == 200
    assert await audit_count(db_session, store_id) == before
    started = await view_as(client, await user_id(db_session, "pick8"))
    assert started.status_code == 200
    seen = set(
        await db_session.scalars(select(AuditLogRow.id).where(AuditLogRow.store_id == store_id))
    )
    response = await client.get(NEW)
    assert response.status_code == 200, response.text
    assert [o["id"] for o in response.json()["orders"]] == [order["id"]]
    added = await db_session.execute(
        select(AuditLogRow.id, AuditLogRow.action).where(AuditLogRow.store_id == store_id)
    )
    assert {action for row_id, action in added.all() if row_id not in seen} <= {
        "impersonation.request"
    }
