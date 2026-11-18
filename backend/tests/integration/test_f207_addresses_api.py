import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.accounts.address_drafts import AddressDraftService
from app.core.accounts.addresses import Address, AddressActor, AddressInput
from app.core.accounts.errors import AddressDefaultConflict
from app.core.ids import new_id
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AddressRow, AuditLogRow
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.addresses import SqlAddressRepo, SqlChatStateRepo
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

PIN = {"lat": "40.7821", "lng": 72.3442, "landmark": "Eski bozor yonida"}


async def add(client, **extra):
    return await client.post("/api/me/addresses", json={**PIN, **extra})


async def test_customer_saves_pin_landmark_phone_and_first_is_default(client, store_id):
    await register(client)
    response = await add(client, street="Navoiy", house="12", label="home")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body == {
        "id": body["id"],
        "label": "home",
        "lat": "40.782100",
        "lng": "72.344200",
        "landmark": "Eski bozor yonida",
        "street": "Navoiy",
        "house": "12",
        "phone": "+998901234567",
        "is_default": True,
    }
    second = (await add(client, landmark="Ko'k darvoza", phone="90 765 43 21")).json()
    assert second["is_default"] is False
    assert second["phone"] == "+998907654321"
    items = (await client.get("/api/me/addresses")).json()["items"]
    assert [i["id"] for i in items] == [body["id"], second["id"]]


async def test_set_default_patch_and_delete_promote_most_recent(client, store_id):
    await register(client)
    first = (await add(client)).json()
    second = (await add(client, landmark="Ikkinchi")).json()
    third = (await add(client, landmark="Uchinchi")).json()
    chosen = await client.post(f"/api/me/addresses/{second['id']}/default")
    assert chosen.json()["is_default"] is True
    patched = await client.patch(f"/api/me/addresses/{first['id']}", json={"house": "7"})
    assert patched.json()["house"] == "7"
    assert (await client.delete(f"/api/me/addresses/{second['id']}")).status_code == 204
    items = (await client.get("/api/me/addresses")).json()["items"]
    assert (items[0]["id"], items[0]["is_default"]) == (third["id"], True)


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({**PIN, "landmark": "a"}, 422, "address.landmark_invalid"),
        ({**PIN, "phone": "0901234567"}, 422, "account.phone_invalid"),
        ({**PIN, "lat": "91"}, 422, None),
        ({**PIN, "lng": "Infinity"}, 422, None),
    ],
)
async def test_create_rejects_bad_input(client, store_id, body, status, code):
    await register(client)
    response = await client.post("/api/me/addresses", json=body)
    assert response.status_code == status
    if code:
        assert response.json()["code"] == code


async def test_eleventh_address_is_refused_with_address_limit(client, store_id):
    await register(client)
    for _ in range(10):
        assert (await add(client)).status_code == 201
    response = await add(client)
    assert response.status_code == 422
    assert response.json()["code"] == "address.limit"


async def test_staff_get_403_and_anonymous_401(client, store_id):
    assert (await client.get("/api/me/addresses")).status_code == 401
    await f007.login(client)
    response = await client.get("/api/me/addresses")
    assert response.status_code == 403
    assert response.json()["code"] == "address.customers_only"


async def test_other_customers_address_is_404_and_bad_id_422(client, store_id):
    await register(client)
    mine = (await add(client)).json()
    client.cookies.clear()
    await register(client, phone="+998 90 111 22 33")
    response = await client.post(f"/api/me/addresses/{mine['id']}/default")
    assert response.status_code == 404
    assert response.json()["code"] == "address.not_found"
    assert (await client.delete(f"/api/me/addresses/{mine['id']}")).status_code == 404
    assert (await client.patch("/api/me/addresses/not-a-uuid", json={})).status_code == 422


async def test_impersonating_admin_writes_are_audited(client, store_id, db_session):
    customer_id = (await register(client)).json()["id"]
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    assert (await add(client)).status_code == 201
    rows = (
        await db_session.scalars(select(AuditLogRow).where(AuditLogRow.action == "address.update"))
    ).all()
    assert len(rows) == 1
    assert rows[0].impersonator_id
    assert rows[0].after["op"] == "create"


async def test_public_maps_returns_tiles_attribution_and_store_centre(client, store_id):
    response = await client.get("/api/public/maps")
    assert response.status_code == 200
    assert response.json() == {
        "tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": "© OpenStreetMap contributors",
        "center_lat": "40.782100",
        "center_lng": "72.344200",
    }


async def test_chat_state_repo_round_trips_and_creates_missing_chat(db_session, store_id):
    repo = SqlChatStateRepo(db_session)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    await repo.set_state(store_id, 424242, {"step": "address_landmark"}, now)
    assert await repo.get_state(store_id, 424242) == {"step": "address_landmark"}
    await repo.set_state(store_id, 424242, None, now)
    assert await repo.get_state(store_id, 424242) is None


@pytest.fixture
async def committed(migrated_database, db_engine):
    application = create_app(
        migrated_database,
        secret_key=f007.SECRET,
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    slug = f"f207-{new_id()}"

    def auth(session):
        return replace(application.state.auth_service(session), store_slug=slug)

    async with unit_of_work() as session:
        sid = (await auth(session).ensure_store_and_owner("zara", f007.PASSWORD)).store_id
        user = await auth(session).register_customer("901234568", "sam-pass1", "Sam", "uz", None)
    yield unit_of_work, application, sid, user.user.id
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in (
            "addresses",
            "telegram_chats",
            "refresh_tokens",
            "audit_log",
            "config_values",
            "users",
        ):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": sid})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": sid})
    await application.state.engine.dispose()


async def test_concurrent_set_default_leaves_exactly_one_default_after_commit(committed):
    unit_of_work, application, _, user_id = committed
    actor = AddressActor(user_id)
    ids = []
    for landmark in ("Bir", "Ikki", "Uch"):
        async with unit_of_work() as session:
            service = application.state.address_service(session)
            ids.append((await service.create(actor, AddressInput(40, 72, landmark))).id)

    async def choose(address_id):
        async with unit_of_work() as session:
            await application.state.address_service(session).set_default(actor, address_id)

    for _ in range(3):
        await asyncio.gather(*(choose(i) for i in ids))
    async with unit_of_work() as session:
        defaults = (
            await session.scalars(
                select(AddressRow.id).where(AddressRow.user_id == user_id, AddressRow.is_default)
            )
        ).all()
    assert len(defaults) == 1


async def test_committed_bot_flow_creates_customer_and_address(committed):
    unit_of_work, application, sid, _ = committed

    def flow(session):
        return AddressDraftService(
            SqlChatStateRepo(session),
            SqlUserRepo(session),
            application.state.address_service(session),
            application.state.address_service(session).audit,
            application.state.clock,
            sid,
        )

    async with unit_of_work() as session:
        await flow(session).create_from_location(98765, "40.5", "72.5")
    async with unit_of_work() as session:
        await flow(session).set_landmark(98765, "Masjid yonida")
    async with unit_of_work() as session:
        address = await flow(session).finish(98765, "901112233", full_name="Zara")
    async with unit_of_work() as session:
        saved = await flow(session).saved(98765)
        assert await flow(session).current(98765) is None
    assert [a.id for a in saved] == [address.id]
    assert saved[0].landmark == "Masjid yonida"


@pytest.mark.parametrize("label", ["home", "work", "other", None])
async def test_label_keys_are_accepted(client, store_id, label):
    await register(client)
    response = await add(client, label=label)
    assert response.status_code == 201, response.text
    assert response.json()["label"] == label


@pytest.mark.parametrize("label", ["Uy", "HOME", "", "boshqa"])
async def test_label_that_is_not_a_key_is_refused(client, store_id, label):
    await register(client)
    response = await add(client, label=label)
    assert response.status_code == 422
    assert response.json()["code"] == "address.label_invalid"
    created = (await add(client)).json()
    patched = await client.patch(f"/api/me/addresses/{created['id']}", json={"label": label})
    assert patched.json()["code"] == "address.label_invalid"


async def test_database_refuses_a_label_that_is_not_a_key(committed):
    unit_of_work, _, sid, user_id = committed
    with pytest.raises(IntegrityError):
        async with unit_of_work() as session:
            await session.execute(
                text(
                    "INSERT INTO addresses (id, store_id, user_id, label, lat, lng, landmark,"
                    " phone, is_default) VALUES (:id, :s, :u, 'Uy', 40, 72, 'Bozor',"
                    " '+998901234568', false)"
                ),
                {"id": new_id(), "s": sid, "u": user_id},
            )


def stored_address(sid, user_id, landmark):
    now = datetime.now(UTC)
    return Address(
        new_id(),
        sid,
        user_id,
        Decimal("40"),
        Decimal("72"),
        landmark,
        "+998901234568",
        True,
        created_at=now,
        updated_at=now,
    )


async def test_repo_maps_a_second_default_to_a_domain_error(committed):
    unit_of_work, _, sid, user_id = committed

    async def two_defaults_added():
        async with unit_of_work() as session:
            repo = SqlAddressRepo(session)
            await repo.add(stored_address(sid, user_id, "Bir"))
            await repo.add(stored_address(sid, user_id, "Ikki"))

    async def second_saved_as_default():
        async with unit_of_work() as session:
            repo = SqlAddressRepo(session)
            await repo.add(stored_address(sid, user_id, "Bir"))
            second = replace(stored_address(sid, user_id, "Ikki"), is_default=False)
            await repo.add(second)
            await repo.save(replace(second, is_default=True))

    with pytest.raises(AddressDefaultConflict):
        await two_defaults_added()
    with pytest.raises(AddressDefaultConflict):
        await second_saved_as_default()


async def test_two_concurrent_first_addresses_leave_exactly_one_default(committed):
    unit_of_work, application, _, user_id = committed
    actor = AddressActor(user_id)

    async def create(landmark):
        async with unit_of_work() as session:
            await application.state.address_service(session).create(
                actor, AddressInput(40, 72, landmark)
            )

    await asyncio.gather(create("Bir"), create("Ikki"))
    async with unit_of_work() as session:
        rows = (
            await session.scalars(select(AddressRow).where(AddressRow.user_id == user_id))
        ).all()
    assert len(rows) == 2
    assert sum(row.is_default for row in rows) == 1
