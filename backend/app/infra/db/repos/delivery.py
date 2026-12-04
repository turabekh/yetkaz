from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.delivery.errors import DeliveryZoneNameTaken
from app.core.delivery.zones import DeliveryZone
from app.infra.db.models import DeliveryZoneRow

NAME_INDEX = "uq_delivery_zones_store_name"


@contextmanager
def zone_constraints() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        if NAME_INDEX in str(exc.orig):
            raise DeliveryZoneNameTaken(fields={"name": "taken"}) from exc
        raise


def zone_from_row(row: DeliveryZoneRow) -> DeliveryZone:
    return DeliveryZone(
        id=row.id,
        store_id=row.store_id,
        name=row.name,
        centre_lat=row.centre_lat,
        centre_lng=row.centre_lng,
        radius_km=row.radius_km,
        fee=row.fee,
        free_from=row.free_from,
        active=row.active,
        created_at=row.created_at,
        updated_at=row.updated_at,
        yandex_only=row.yandex_only,
    )


def zone_values(zone: DeliveryZone) -> dict:
    return {
        "name": zone.name,
        "centre_lat": zone.centre_lat,
        "centre_lng": zone.centre_lng,
        "radius_km": zone.radius_km,
        "fee": zone.fee,
        "free_from": zone.free_from,
        "active": zone.active,
        "yandex_only": zone.yandex_only,
        "updated_at": zone.updated_at,
    }


class SqlDeliveryZoneRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list(self, store_id: str) -> list[DeliveryZone]:
        rows = await self.session.scalars(
            select(DeliveryZoneRow)
            .where(DeliveryZoneRow.store_id == store_id)
            .order_by(DeliveryZoneRow.name, DeliveryZoneRow.id)
        )
        return [zone_from_row(row) for row in rows]

    async def get(self, store_id: str, zone_id: str) -> DeliveryZone | None:
        row = await self.session.scalar(
            select(DeliveryZoneRow).where(
                DeliveryZoneRow.store_id == store_id, DeliveryZoneRow.id == zone_id
            )
        )
        return zone_from_row(row) if row else None

    async def add(self, zone: DeliveryZone) -> None:
        with zone_constraints():
            async with self.session.begin_nested():
                self.session.add(
                    DeliveryZoneRow(
                        id=zone.id,
                        store_id=zone.store_id,
                        created_at=zone.created_at,
                        **zone_values(zone),
                    )
                )

    async def save(self, zone: DeliveryZone) -> None:
        with zone_constraints():
            async with self.session.begin_nested():
                await self.session.execute(
                    update(DeliveryZoneRow)
                    .where(DeliveryZoneRow.store_id == zone.store_id, DeliveryZoneRow.id == zone.id)
                    .values(**zone_values(zone))
                    .execution_options(synchronize_session=False)
                )

    async def delete(self, store_id: str, zone_id: str) -> None:
        await self.session.execute(
            delete(DeliveryZoneRow)
            .where(DeliveryZoneRow.store_id == store_id, DeliveryZoneRow.id == zone_id)
            .execution_options(synchronize_session=False)
        )
