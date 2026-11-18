from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation

from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import (
    NEGATIVE_TYPES,
    POSITIVE_TYPES,
    QTY_PLACES,
    ZERO,
    Availability,
    Movement,
    MovementDraft,
    MovementType,
    PostResult,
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
from app.core.inventory.ports import InventoryRepo, SettingsReader

MAX_QTY = Decimal("999999999.999")
MAX_COST = 2**53 - 1


def quantise(qty: Decimal | int | str) -> Decimal:
    try:
        value = Decimal(qty)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise InventoryQuantityInvalid(fields={"qty": "invalid"}) from exc
    if not value.is_finite() or value.quantize(QTY_PLACES) != value or abs(value) > MAX_QTY:
        raise InventoryQuantityInvalid(fields={"qty": "invalid"})
    return value.quantize(QTY_PLACES)


def check_sign(kind: MovementType, qty: Decimal) -> None:
    if kind in POSITIVE_TYPES and qty <= 0:
        raise InventoryWrongSign(fields={"qty": "must_be_positive"})
    if kind in NEGATIVE_TYPES and qty >= 0:
        raise InventoryWrongSign(fields={"qty": "must_be_negative"})
    if qty == 0:
        raise InventoryWrongSign(fields={"qty": "must_not_be_zero"})


def availability(
    level: StockLevel | None, threshold: Decimal | None, low_default: Decimal
) -> Availability:
    available = level.available if level else ZERO
    if available <= 0:
        return Availability.OUT
    if available <= (threshold if threshold is not None else low_default):
        return Availability.LOW
    return Availability.IN


@dataclass
class InventoryService:
    repo: InventoryRepo
    settings: SettingsReader
    clock: Clock

    def validate(self, draft: MovementDraft) -> MovementDraft:
        try:
            kind = MovementType(draft.type)
        except ValueError as exc:
            raise InventoryTypeInvalid(fields={"type": "invalid"}) from exc
        qty = quantise(draft.qty)
        check_sign(kind, qty)
        if draft.unit_cost is not None and (
            isinstance(draft.unit_cost, bool)
            or not isinstance(draft.unit_cost, int)
            or not 0 <= draft.unit_cost <= MAX_COST
        ):
            raise InventoryCostInvalid(fields={"unit_cost": "invalid"})
        return replace(draft, type=kind, qty=qty)

    async def require_products(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Decimal | None]:
        thresholds = await self.repo.thresholds(store_id, product_ids)
        if set(product_ids) - set(thresholds):
            raise InventoryProductNotFound(fields={"product_id": "not_found"})
        return thresholds

    async def post(
        self, store_id: str, drafts: Sequence[MovementDraft], actor_id: str | None = None
    ) -> PostResult:
        if not drafts:
            raise InventoryNothingToPost()
        valid = [self.validate(d) for d in drafts]
        product_ids = sorted({d.product_id for d in valid})
        await self.require_products(store_id, product_ids)
        levels = await self.repo.lock_levels(store_id, product_ids)
        now = self.clock.now()
        delta: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for draft in valid:
            delta[draft.product_id] += draft.qty
        allow_negative = await self.settings.get("inventory.allow_negative", store_id)
        changed = []
        for product_id in product_ids:
            level = levels[product_id]
            after = level.on_hand + delta[product_id]
            if not allow_negative and delta[product_id] < 0 and after < 0:
                raise InventoryNegativeNotAllowed(fields={"product_id": product_id})
            if abs(after) > MAX_QTY:
                raise InventoryQuantityInvalid(fields={"qty": "out_of_range"})
            level.on_hand = after
            level.updated_at = now
            changed.append(level)
        movements = [
            Movement(
                id=new_id(),
                store_id=store_id,
                product_id=d.product_id,
                qty=d.qty,
                type=d.type,
                ref_type=d.ref_type,
                ref_id=d.ref_id,
                unit_cost=d.unit_cost,
                expiry_date=d.expiry_date,
                user_id=actor_id,
                note=d.note,
                created_at=now,
            )
            for d in valid
        ]
        await self.repo.add_movements(movements)
        await self.repo.save_levels(changed)
        for movement in movements:
            if movement.type is MovementType.RECEIPT and movement.unit_cost is not None:
                await self.repo.set_last_cost(store_id, movement.product_id, movement.unit_cost)
        return PostResult(movements, {level.product_id: level for level in changed})

    async def reserve(
        self, store_id: str, ref_type: str, ref_id: str, lines: Sequence[ReservationLine]
    ) -> dict[str, StockLevel]:
        if not lines:
            raise InventoryNothingToPost()
        wanted: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for line in lines:
            qty = quantise(line.qty)
            if qty <= 0:
                raise InventoryWrongSign(fields={"qty": "must_be_positive"})
            wanted[line.product_id] += qty
        product_ids = sorted(wanted)
        await self.require_products(store_id, product_ids)
        levels = await self.repo.lock_levels(store_id, product_ids)
        already = {
            r.product_id for r in await self.repo.open_reservations(store_id, ref_type, ref_id)
        }
        now = self.clock.now()
        new = []
        changed = []
        for product_id in product_ids:
            if product_id in already:
                continue
            level = levels[product_id]
            level.reserved += wanted[product_id]
            level.updated_at = now
            changed.append(level)
            new.append(
                Reservation(
                    new_id(), store_id, product_id, wanted[product_id], ref_type, ref_id, now
                )
            )
        await self.repo.add_reservations(new)
        await self.repo.save_levels(changed)
        return levels

    async def release(
        self, store_id: str, ref_type: str, ref_id: str, product_id: str | None = None
    ) -> dict[str, StockLevel]:
        open_rows = await self.repo.open_reservations(store_id, ref_type, ref_id, product_id)
        if not open_rows:
            return {}
        product_ids = sorted({r.product_id for r in open_rows})
        levels = await self.repo.lock_levels(store_id, product_ids)
        open_rows = [
            r
            for r in await self.repo.open_reservations(store_id, ref_type, ref_id, product_id)
            if r.product_id in levels
        ]
        now = self.clock.now()
        for row in open_rows:
            level = levels[row.product_id]
            level.reserved = level.reserved - row.qty
            level.updated_at = now
        await self.repo.mark_released(store_id, [r.id for r in open_rows], now)
        touched = {r.product_id for r in open_rows}
        await self.repo.save_levels([levels[p] for p in product_ids if p in touched])
        return {p: levels[p] for p in touched}

    async def lock_levels(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, StockLevel]:
        return await self.repo.lock_levels(store_id, sorted(product_ids))

    async def allows_negative(self, store_id: str) -> bool:
        return bool(await self.settings.get("inventory.allow_negative", store_id))

    async def levels_for(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, StockLevel]:
        found = await self.repo.levels(store_id, product_ids)
        return {p: found.get(p) or StockLevel(store_id, p) for p in product_ids}

    async def availability_for(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Availability]:
        thresholds = await self.repo.thresholds(store_id, product_ids)
        levels = await self.repo.levels(store_id, product_ids)
        low_default = Decimal(await self.settings.get("inventory.low_default", store_id))
        return {p: availability(levels.get(p), thresholds.get(p), low_default) for p in thresholds}
