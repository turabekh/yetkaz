from decimal import Decimal

import pytest

from app.core.clock import FixedClock
from app.core.inventory.entities import (
    Availability,
    MovementDraft,
    MovementType,
    Reservation,
    ReservationLine,
    StockLevel,
)
from app.core.inventory.errors import (
    InventoryCostInvalid,
    InventoryNegativeNotAllowed,
    InventoryNothingToPost,
    InventoryProductNotFound,
    InventoryQuantityInvalid,
    InventoryTypeInvalid,
    InventoryWrongSign,
)
from app.core.inventory.fakes import FakeSettings, InMemoryInventoryRepo
from app.core.inventory.service import InventoryService, availability
from app.core.settings.registry import REGISTRY

STORE = "store-1"
T = MovementType


def build(**settings) -> tuple[InventoryService, InMemoryInventoryRepo]:
    repo = InMemoryInventoryRepo()
    for product_id in ("p-a", "p-b", "p-c"):
        repo.add_product(STORE, product_id)
    return InventoryService(repo, FakeSettings(settings), FixedClock()), repo


def move(product_id: str, qty: str, kind: MovementType = T.RECEIPT, **extra) -> MovementDraft:
    return MovementDraft(product_id, Decimal(qty), kind, "test", **extra)


async def test_post_inserts_movements_and_updates_on_hand():
    service, repo = build()
    result = await service.post(
        STORE, [move("p-a", "5"), move("p-a", "-1.250", T.SALE_INSTORE)], "u1"
    )
    assert result.levels["p-a"].on_hand == Decimal("3.750")
    assert repo.stock[(STORE, "p-a")].on_hand == Decimal("3.750")
    assert [m.qty for m in repo.movements] == [Decimal("5.000"), Decimal("-1.250")]
    assert all(m.user_id == "u1" for m in repo.movements)


async def test_post_locks_levels_in_product_id_order():
    service, repo = build()
    await service.post(STORE, [move("p-c", "1"), move("p-a", "1"), move("p-b", "1")])
    assert repo.lock_calls == [["p-a", "p-b", "p-c"]]


@pytest.mark.parametrize(
    ("kind", "qty"),
    [
        (T.RECEIPT, "-1"),
        (T.RETURN, "0"),
        (T.SALE_ONLINE, "1"),
        (T.SALE_INSTORE, "2"),
        (T.WRITEOFF, "0.5"),
        (T.ADJUST, "0"),
    ],
)
async def test_post_rejects_quantity_sign_that_does_not_match_type(kind, qty):
    service, repo = build()
    with pytest.raises(InventoryWrongSign):
        await service.post(STORE, [move("p-a", qty, kind)])
    assert repo.movements == []


@pytest.mark.parametrize("qty", ["1.0001", "NaN", "Infinity", "1000000000"])
async def test_post_rejects_quantities_beyond_three_places_or_not_finite(qty):
    service, _ = build()
    with pytest.raises(InventoryQuantityInvalid):
        await service.post(STORE, [move("p-a", qty, T.ADJUST)])


async def test_post_quantises_to_three_places():
    service, repo = build()
    await service.post(STORE, [move("p-a", "2.1")])
    assert str(repo.movements[0].qty) == "2.100"


async def test_post_rejects_unknown_product_and_empty_batch():
    service, _ = build()
    with pytest.raises(InventoryProductNotFound):
        await service.post(STORE, [move("p-x", "1")])
    with pytest.raises(InventoryNothingToPost):
        await service.post(STORE, [])


@pytest.mark.parametrize("cost", [-1, 2**53, 1.5, True])
async def test_post_rejects_invalid_unit_cost(cost):
    service, _ = build()
    with pytest.raises(InventoryCostInvalid):
        await service.post(STORE, [move("p-a", "1", unit_cost=cost)])


async def test_receipt_with_unit_cost_sets_last_cost():
    service, repo = build()
    await service.post(STORE, [move("p-a", "1", unit_cost=7000), move("p-b", "-1", T.ADJUST)])
    assert repo.last_costs == {(STORE, "p-a"): 7000}


async def test_negative_on_hand_allowed_by_default():
    service, repo = build()
    await service.post(STORE, [move("p-a", "-2", T.SALE_INSTORE)])
    assert repo.stock[(STORE, "p-a")].on_hand == Decimal("-2.000")


async def test_negative_on_hand_refused_when_setting_is_off():
    service, repo = build(**{"inventory.allow_negative": False})
    await service.post(STORE, [move("p-a", "1")])
    with pytest.raises(InventoryNegativeNotAllowed) as error:
        await service.post(STORE, [move("p-a", "-2", T.WRITEOFF)])
    assert error.value.code == "inventory.negative_not_allowed"
    assert repo.stock[(STORE, "p-a")].on_hand == Decimal("1.000")
    assert len(repo.movements) == 1


async def test_reserve_raises_reserved_and_release_lowers_it_exactly():
    service, repo = build()
    await service.post(STORE, [move("p-a", "10")])
    await service.reserve(
        STORE,
        "order",
        "o1",
        [ReservationLine("p-a", Decimal("2")), ReservationLine("p-a", Decimal("1.5"))],
    )
    level = repo.stock[(STORE, "p-a")]
    assert level.reserved == Decimal("3.500")
    assert level.available == Decimal("6.500")
    await service.release(STORE, "order", "o1", "p-a")
    assert repo.stock[(STORE, "p-a")].reserved == Decimal("0.000")


async def test_release_twice_is_a_no_op():
    service, repo = build()
    await service.reserve(STORE, "order", "o1", [ReservationLine("p-a", Decimal("2"))])
    await service.reserve(STORE, "order", "o2", [ReservationLine("p-a", Decimal("1"))])
    await service.release(STORE, "order", "o1")
    assert await service.release(STORE, "order", "o1") == {}
    assert repo.stock[(STORE, "p-a")].reserved == Decimal("1.000")


async def test_reserve_same_ref_twice_is_a_no_op():
    service, repo = build()
    lines = [ReservationLine("p-a", Decimal("2"))]
    await service.reserve(STORE, "order", "o1", lines)
    await service.reserve(STORE, "order", "o1", lines)
    assert repo.stock[(STORE, "p-a")].reserved == Decimal("2.000")


async def test_release_one_product_keeps_the_others_reserved():
    service, repo = build()
    await service.reserve(
        STORE,
        "order",
        "o1",
        [ReservationLine("p-a", Decimal("1")), ReservationLine("p-b", Decimal("4"))],
    )
    await service.release(STORE, "order", "o1", "p-a")
    assert repo.stock[(STORE, "p-a")].reserved == Decimal("0.000")
    assert repo.stock[(STORE, "p-b")].reserved == Decimal("4.000")


async def test_reserve_rejects_non_positive_quantity():
    service, _ = build()
    with pytest.raises(InventoryWrongSign):
        await service.reserve(STORE, "order", "o1", [ReservationLine("p-a", Decimal("0"))])


AVAILABILITY_CASES = [
    ("0", "0", None, "0", Availability.OUT),
    ("5", "5", None, "0", Availability.OUT),
    ("-1", "0", None, "3", Availability.OUT),
    ("3", "0", None, "3", Availability.LOW),
    ("3.001", "0", None, "3", Availability.IN),
    ("5", "1", "4", "0", Availability.LOW),
    ("10", "1", "4", "20", Availability.IN),
    ("0.001", "0", None, "0", Availability.IN),
]


@pytest.mark.parametrize(
    ("on_hand", "reserved", "threshold", "low_default", "expected"), AVAILABILITY_CASES
)
def test_availability_is_out_low_or_in(on_hand, reserved, threshold, low_default, expected):
    level = StockLevel(STORE, "p-a", Decimal(on_hand), Decimal(reserved))
    limit = Decimal(threshold) if threshold is not None else None
    assert availability(level, limit, Decimal(low_default)) is expected


def test_availability_without_a_level_row_is_out():
    assert availability(None, None, Decimal(0)) is Availability.OUT


async def test_availability_for_uses_product_threshold_then_low_default():
    service, repo = build(**{"inventory.low_default": Decimal("2")})
    repo.add_product(STORE, "p-t", Decimal("10"))
    await service.post(STORE, [move("p-a", "2"), move("p-b", "5"), move("p-t", "5")])
    result = await service.availability_for(STORE, ["p-a", "p-b", "p-c", "p-t"])
    assert result == {
        "p-a": Availability.LOW,
        "p-b": Availability.IN,
        "p-c": Availability.OUT,
        "p-t": Availability.LOW,
    }


async def test_levels_for_returns_zero_levels_for_products_never_moved():
    service, _ = build()
    levels = await service.levels_for(STORE, ["p-c"])
    assert levels["p-c"].on_hand == Decimal("0.000")


def test_inventory_settings_are_registered_with_defaults():
    assert REGISTRY["inventory.allow_negative"].default is True
    assert REGISTRY["inventory.low_default"].default == Decimal("0")
    assert REGISTRY["inventory.low_default"].group == "inventory"


@pytest.mark.parametrize(
    ("kind", "qty"),
    [(T.RECEIPT, "2"), (T.RETURN, "1.5"), (T.ADJUST, "3")],
)
async def test_stock_raising_post_into_negative_stock_succeeds_with_setting_off(kind, qty):
    service, repo = build()
    await service.post(STORE, [move("p-a", "-5", T.SALE_ONLINE)])
    service.settings.values["inventory.allow_negative"] = False
    await service.post(STORE, [move("p-a", qty, kind)])
    assert repo.stock[(STORE, "p-a")].on_hand == Decimal("-5") + Decimal(qty)


async def test_sale_ending_below_zero_is_refused_with_setting_off():
    service, repo = build(**{"inventory.allow_negative": False})
    await service.post(STORE, [move("p-a", "2")])
    with pytest.raises(InventoryNegativeNotAllowed):
        await service.post(STORE, [move("p-a", "-2.001", T.SALE_ONLINE)])
    assert repo.stock[(STORE, "p-a")].on_hand == Decimal("2.000")


async def test_post_rejects_unknown_movement_type_as_validation_error():
    service, repo = build()
    with pytest.raises(InventoryTypeInvalid) as error:
        await service.post(STORE, [MovementDraft("p-a", Decimal("1"), "gift", "test")])
    assert error.value.code == "inventory.type_invalid"
    assert error.value.status == 422
    assert repo.movements == []


class RacingRepo(InMemoryInventoryRepo):
    async def lock_levels(self, store_id, product_ids):
        levels = await super().lock_levels(store_id, product_ids)
        if getattr(self, "armed", False):
            self.armed = False
            self.reservations.append(
                Reservation("late", store_id, "p-b", Decimal("1"), "order", "o-1", self.now)
            )
        return levels


async def test_release_ignores_reservation_added_for_an_unlocked_product():
    repo = RacingRepo()
    for product_id in ("p-a", "p-b"):
        repo.add_product(STORE, product_id)
    service = InventoryService(repo, FakeSettings(), FixedClock())
    repo.now = FixedClock().now()
    await service.reserve(STORE, "order", "o-1", [ReservationLine("p-a", Decimal("2"))])
    repo.armed = True
    released = await service.release(STORE, "order", "o-1")
    assert set(released) == {"p-a"}
    assert repo.stock[(STORE, "p-a")].reserved == Decimal("0.000")


async def test_release_subtracts_exactly_without_clamping():
    service, repo = build()
    await service.reserve(STORE, "order", "o-1", [ReservationLine("p-a", Decimal("2"))])
    repo.stock[(STORE, "p-a")].reserved = Decimal("1.000")
    released = await service.release(STORE, "order", "o-1")
    assert released["p-a"].reserved == Decimal("-1.000")
