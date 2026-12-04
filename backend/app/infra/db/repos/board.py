from datetime import datetime
from typing import Any

from sqlalchemy import String, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY

from app.core.fulfilment.picking import first_name
from app.core.orders.board import BoardCourier, BoardPerson, BoardRepo, BoardRow, BoardSummary

STATUSES = bindparam("statuses", type_=ARRAY(String))

COUNTS_SQL = text(
    "SELECT status, count(*) FROM orders"
    " WHERE store_id = :store_id AND status = ANY(:statuses) GROUP BY status"
).bindparams(STATUSES)

ROWS_SQL = text(
    """
    WITH ranked AS (
        SELECT o.*, row_number() OVER (
            PARTITION BY o.status ORDER BY o.placed_at, o.number
        ) AS rn
        FROM orders o
        WHERE o.store_id = :store_id AND o.status = ANY(:statuses)
    )
    SELECT r.id, r.number, r.status, r.placed_at,
        coalesce(
            (SELECT max(e.created_at) FROM order_events e WHERE e.order_id = r.id),
            r.placed_at
        ) AS status_since,
        c.full_name AS customer_name,
        coalesce(nullif(r.address->>'phone', ''), c.phone) AS customer_phone,
        r.address->>'landmark' AS landmark,
        r.total, r.amount_paid, r.payment_method, r.payment_status,
        p.id AS picker_id, coalesce(p.full_name, p.username) AS picker_name,
        d.courier_id, coalesce(k.full_name, k.username) AS courier_name,
        d.status AS delivery_status, d.provider AS delivery_provider, d.tracking_url,
        d.auto AS delivery_auto, r.dispatch_hold,
        (
            SELECT count(*) FROM substitution_requests q
            WHERE q.order_id = r.id AND q.status = 'pending'
        ) AS pending_requests
    FROM ranked r
    JOIN users c ON c.id = r.customer_id
    LEFT JOIN users p ON p.id = r.picker_id
    LEFT JOIN LATERAL (
        SELECT dd.courier_id, dd.status, dd.provider, dd.tracking_url, dd.auto
        FROM deliveries dd
        WHERE dd.order_id = r.id AND dd.status NOT IN ('reassigned', 'cancelled')
        ORDER BY dd.assigned_at DESC, dd.id DESC LIMIT 1
    ) d ON true
    LEFT JOIN users k ON k.id = d.courier_id
    WHERE r.rn <= :per_status
    ORDER BY r.placed_at, r.number
    """
).bindparams(STATUSES)

FINISHED_SQL = text(
    """
    SELECT
        count(DISTINCT e.order_id) FILTER (
            WHERE e.to_status = 'delivered' AND o.status = 'delivered'
        ),
        count(DISTINCT e.order_id) FILTER (
            WHERE e.to_status = 'cancelled' AND o.status = 'cancelled'
        )
    FROM order_events e
    JOIN orders o ON o.id = e.order_id
    WHERE e.store_id = :store_id AND o.store_id = :store_id
        AND e.created_at >= :low AND e.created_at < :high
        AND e.to_status IN ('delivered', 'cancelled')
    """
)

VERSION_SQL = text(
    """
    SELECT md5(concat_ws('|',
        (SELECT max(created_at) FROM order_events WHERE store_id = :store_id),
        (
            SELECT string_agg(
                o.id::text || ':' || o.status || ':' || coalesce(o.picker_id::text, '')
                || ':' || o.total || ':' || o.amount_paid || ':' || o.payment_status
                || ':' || o.payment_method || ':' || coalesce(o.dispatch_hold, ''),
                ',' ORDER BY o.id
            )
            FROM orders o WHERE o.store_id = :store_id AND o.status = ANY(:statuses)
        ),
        (
            SELECT string_agg(
                d.id::text || ':' || d.status || ':' || coalesce(d.tracking_url, ''),
                ',' ORDER BY d.id
            )
            FROM deliveries d JOIN orders o ON o.id = d.order_id
            WHERE d.store_id = :store_id AND o.status = ANY(:statuses)
        ),
        (
            SELECT string_agg(q.id::text || ':' || q.status, ',' ORDER BY q.id)
            FROM substitution_requests q JOIN orders o ON o.id = q.order_id
            WHERE q.store_id = :store_id AND o.status = ANY(:statuses)
        )
    ))
    """
).bindparams(STATUSES)


def board_row(row: Any) -> BoardRow:
    return BoardRow(
        id=str(row.id),
        number=int(row.number),
        status=row.status,
        placed_at=row.placed_at,
        status_since=row.status_since,
        customer_name=first_name(row.customer_name),
        customer_phone=row.customer_phone,
        landmark=row.landmark,
        total=int(row.total),
        amount_paid=int(row.amount_paid),
        payment_method=row.payment_method,
        payment_status=row.payment_status,
        picker=BoardPerson(str(row.picker_id), row.picker_name) if row.picker_id else None,
        courier=(
            BoardCourier(str(row.courier_id), row.courier_name, row.delivery_status)
            if row.courier_id
            else None
        ),
        pending_requests=int(row.pending_requests),
        delivery_provider=row.delivery_provider,
        delivery_status=row.delivery_status,
        tracking_url=row.tracking_url,
        delivery_auto=bool(row.delivery_auto),
        dispatch_hold=row.dispatch_hold,
    )


class SqlBoardRepo(BoardRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def counts(self, store_id: str, statuses: tuple[str, ...]) -> dict[str, int]:
        result = await self.session.execute(
            COUNTS_SQL, {"store_id": store_id, "statuses": list(statuses)}
        )
        return {status: int(count) for status, count in result.all()}

    async def rows(
        self, store_id: str, statuses: tuple[str, ...], per_status: int
    ) -> list[BoardRow]:
        result = await self.session.execute(
            ROWS_SQL,
            {"store_id": store_id, "statuses": list(statuses), "per_status": per_status},
        )
        return [board_row(row) for row in result.all()]

    async def finished_between(self, store_id: str, low: datetime, high: datetime) -> BoardSummary:
        result = await self.session.execute(
            FINISHED_SQL, {"store_id": store_id, "low": low, "high": high}
        )
        delivered, cancelled = result.one()
        return BoardSummary(int(delivered), int(cancelled))

    async def version(self, store_id: str, statuses: tuple[str, ...]) -> str:
        return str(
            await self.session.scalar(
                VERSION_SQL, {"store_id": store_id, "statuses": list(statuses)}
            )
        )
