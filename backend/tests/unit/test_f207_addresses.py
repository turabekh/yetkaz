from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from app.core.accounts.address_drafts import (
    STEP_LANDMARK,
    STEP_PHONE,
    AddressDraftService,
    draft_from_state,
)
from app.core.accounts.addresses import (
    ADDRESS_LIMIT,
    Address,
    AddressActor,
    AddressInput,
    AddressService,
)
from app.core.accounts.entities import Role, User
from app.core.accounts.errors import (
    AddressCustomersOnly,
    AddressDraftMissing,
    AddressLandmarkInvalid,
    AddressLimit,
    AddressNotFound,
    AddressPhoneRequired,
    AddressPinInvalid,
    PhoneInvalid,
)
from app.core.accounts.fakes import InMemoryUserRepo
from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.settings.errors import InvalidType
from app.core.settings.registry import REGISTRY
from app.core.settings.service import coerce

STORE = "store-1"


class InMemoryAddressRepo:
    def __init__(self) -> None:
        self.rows: dict[str, Address] = {}
        self.locks: list[str] = []

    async def lock_owner(self, store_id, user_id):
        self.locks.append(user_id)

    async def list(self, store_id, user_id):
        own = [a for a in self.rows.values() if a.user_id == user_id]
        return sorted(own, key=lambda a: (not a.is_default, -a.created_at.timestamp()))

    async def get(self, store_id, user_id, address_id):
        found = self.rows.get(address_id)
        return found if found and found.user_id == user_id else None

    async def add(self, address):
        self.rows[address.id] = address

    async def save(self, address):
        self.rows[address.id] = address

    async def delete(self, store_id, address_id):
        self.rows.pop(address_id, None)

    async def clear_default(self, store_id, user_id):
        for key, value in list(self.rows.items()):
            if value.user_id == user_id:
                self.rows[key] = replace(value, is_default=False)


class InMemoryChatStates:
    def __init__(self) -> None:
        self.states: dict[int, dict | None] = {}

    async def get_state(self, store_id, telegram_id):
        return self.states.get(telegram_id)

    async def set_state(self, store_id, telegram_id, state, now):
        self.states[telegram_id] = state


def customer(user_id="ali", phone="+998901234567", telegram_id=None, roles=(Role.CUSTOMER,)):
    return User(user_id, STORE, None, "", roles, phone=phone, telegram_id=telegram_id)


@pytest.fixture
def world():
    clock = FixedClock()
    users = InMemoryUserRepo()
    repo = InMemoryAddressRepo()
    audit_repo = InMemoryAuditRepo()
    audit = AuditService(audit_repo, clock, AuditContext())
    service = AddressService(repo, users, audit, clock)
    users.rows["ali"] = customer()
    return clock, users, repo, service, audit_repo


def pin(landmark="Eski bozor yonida", **extra):
    return AddressInput(Decimal("40.78"), Decimal("72.34"), landmark, **extra)


ALI = AddressActor("ali")


async def test_first_address_is_default_with_account_phone_and_six_place_pin(world):
    _, _, _, service, _ = world
    address = await service.create(ALI, pin("  Eski   bozor yonida "))
    assert address.is_default
    assert address.phone == "+998901234567"
    assert address.landmark == "Eski bozor yonida"
    assert str(address.lat) == "40.780000"


async def test_several_addresses_per_customer_only_first_is_default(world):
    clock, _, _, service, _ = world
    await service.create(ALI, pin())
    clock.advance(timedelta(seconds=1))
    second = await service.create(ALI, pin("Ko'k darvoza", phone="90 765 43 21"))
    assert not second.is_default
    assert second.phone == "+998907654321"
    assert len(await service.list(ALI)) == 2


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (pin("a"), AddressLandmarkInvalid),
        (pin("x" * 201), AddressLandmarkInvalid),
        (pin(phone="0901234567"), PhoneInvalid),
        (AddressInput(Decimal("91"), Decimal("72"), "Bozor"), AddressPinInvalid),
        (AddressInput(Decimal("40"), Decimal("-181"), "Bozor"), AddressPinInvalid),
        (AddressInput(Decimal("NaN"), Decimal("72"), "Bozor"), AddressPinInvalid),
    ],
)
async def test_create_rejects_bad_landmark_phone_and_pin(world, data, error):
    _, _, _, service, _ = world
    with pytest.raises(error):
        await service.create(ALI, data)


async def test_phone_required_when_account_has_none(world):
    _, users, _, service, _ = world
    users.rows["ali"] = customer(phone=None, telegram_id=7)
    with pytest.raises(AddressPhoneRequired):
        await service.create(ALI, pin())


async def test_limit_of_ten_addresses_per_customer(world):
    clock, _, _, service, _ = world
    for _ in range(ADDRESS_LIMIT):
        clock.advance(timedelta(seconds=1))
        await service.create(ALI, pin())
    with pytest.raises(AddressLimit):
        await service.create(ALI, pin())


async def test_deleting_default_promotes_most_recent_remaining(world):
    clock, _, repo, service, _ = world
    first = await service.create(ALI, pin("Birinchi"))
    clock.advance(timedelta(seconds=1))
    await service.create(ALI, pin("Ikkinchi"))
    clock.advance(timedelta(seconds=1))
    third = await service.create(ALI, pin("Uchinchi"))
    await service.delete(ALI, first.id)
    defaults = [a.id for a in repo.rows.values() if a.is_default]
    assert defaults == [third.id]


async def test_set_default_moves_the_flag_and_locks_the_owner(world):
    clock, _, repo, service, _ = world
    first = await service.create(ALI, pin())
    clock.advance(timedelta(seconds=1))
    second = await service.create(ALI, pin())
    repo.locks.clear()
    await service.set_default(ALI, second.id)
    assert repo.locks == ["ali"]
    assert not repo.rows[first.id].is_default
    assert repo.rows[second.id].is_default


async def test_other_customers_address_is_not_found(world):
    _, users, _, service, _ = world
    users.rows["zara"] = customer("zara", phone="+998901111111")
    mine = await service.create(ALI, pin())
    zara = AddressActor("zara")
    for call in (
        service.set_default(zara, mine.id),
        service.delete(zara, mine.id),
        service.update(zara, mine.id, {"landmark": "Boshqa"}),
    ):
        with pytest.raises(AddressNotFound):
            await call


async def test_staff_cannot_keep_addresses(world):
    _, users, _, service, _ = world
    users.rows["sam"] = customer("sam", roles=(Role.ADMIN,))
    with pytest.raises(AddressCustomersOnly):
        await service.list(AddressActor("sam"))


async def test_update_changes_only_given_fields_and_rejects_empty_phone(world):
    _, _, _, service, _ = world
    address = await service.create(ALI, pin(street="Navoiy"))
    updated = await service.update(ALI, address.id, {"house": " 12 ", "unknown": "x"})
    assert (updated.house, updated.street, updated.landmark) == ("12", "Navoiy", address.landmark)
    with pytest.raises(AddressPhoneRequired):
        await service.update(ALI, address.id, {"phone": None})


async def test_impersonated_writes_are_audited_and_own_writes_are_not(world):
    _, _, _, service, audit_repo = world
    await service.create(ALI, pin())
    assert audit_repo.rows == []
    await service.create(AddressActor("ali", impersonator_id="admin"), pin())
    assert [r.action for r in audit_repo.rows] == ["address.update"]
    assert audit_repo.rows[0].after["impersonator"] == "admin"


@pytest.fixture
def drafts(world):
    clock, users, _, service, audit_repo = world
    states = InMemoryChatStates()
    audit = AuditService(audit_repo, clock, AuditContext())
    return clock, users, states, AddressDraftService(states, users, service, audit, clock, STORE)


async def test_bot_draft_walks_location_landmark_phone_and_creates_a_customer(drafts):
    _, users, states, flow = drafts
    draft = await flow.create_from_location(555, 40.7821, 72.3442)
    assert draft.step == STEP_LANDMARK
    assert states.states[555]["lat"] == "40.782100"
    draft = await flow.set_landmark(555, "Eski bozor yonida, ko'k darvoza")
    assert draft.step == STEP_PHONE
    address = await flow.finish(555, "+998 90 765 43 21", full_name="Ali")
    assert address.is_default
    assert address.phone == "+998907654321"
    assert states.states[555] is None
    created = await users.get_customer_by_telegram_id(STORE, 555)
    assert created is not None
    assert created.full_name == "Ali"
    assert [a.id for a in await flow.saved(555)] == [address.id]


async def test_bot_draft_expires_after_thirty_minutes(drafts):
    clock, _, _, flow = drafts
    await flow.create_from_location(555, "40.1", "72.1")
    clock.advance(timedelta(minutes=31))
    assert await flow.current(555) is None
    with pytest.raises(AddressDraftMissing):
        await flow.set_landmark(555, "Bozor")


async def test_bot_draft_steps_must_come_in_order_and_cancel_clears(drafts):
    _, _, states, flow = drafts
    await flow.create_from_location(555, "40.1", "72.1")
    with pytest.raises(AddressDraftMissing):
        await flow.finish(555, "901234567")
    assert await flow.cancel(555)
    assert states.states[555] is None
    assert not await flow.cancel(555)


async def test_bot_reuses_existing_telegram_customer_and_saved_is_empty_without_one(drafts):
    _, users, _, flow = drafts
    assert await flow.saved(777) == []
    users.rows["ali"] = customer(telegram_id=777)
    await flow.create_from_location(777, "40.1", "72.1")
    await flow.set_landmark(777, "Bozor")
    address = await flow.finish(777, "901234567")
    assert address.user_id == "ali"


def test_corrupt_chat_state_reads_as_no_draft():
    assert draft_from_state({"step": "address_phone", "lat": "x"}) is None
    assert draft_from_state({"step": "other"}) is None
    assert draft_from_state(None) is None


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", True),
        ("https://{s}.tile.example.uz/{z}/{x}/{y}{r}.png", True),
        ("https://tile.example.uz/{z}/{x}.png", False),
        ("https://tile.example.uz/{z}/{x}/{y}/{token}.png", False),
        ("https://tile.example.uz/{z}/{x}/{y}{.png", False),
        ("http://tile.example.uz/{z}/{x}/{y}.png", False),
    ],
)
def test_tile_url_needs_z_x_y_and_only_known_placeholders(value, ok):
    definition = REGISTRY["maps.tile_url"]
    if ok:
        assert coerce(definition, value) == value
    else:
        with pytest.raises(InvalidType):
            coerce(definition, value)


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("© OpenStreetMap contributors", True),
        ('<a href="https://x.uz">x</a>', False),
        ("tiles > all", False),
    ],
)
def test_map_attribution_is_plain_text(value, ok):
    definition = REGISTRY["maps.attribution"]
    if ok:
        assert coerce(definition, value) == value
    else:
        with pytest.raises(InvalidType):
            coerce(definition, value)
