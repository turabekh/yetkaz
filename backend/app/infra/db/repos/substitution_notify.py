from typing import Any

from sqlalchemy import select, update

from app.core.fulfilment.substitution_notify import RequestNotice
from app.infra.db.models import (
    OrderItemRow,
    OrderRow,
    ProductRow,
    SubstitutionRequestRow,
    UserRow,
)


class SqlRequestNoticeRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def notice(self, store_id: str, request_id: str) -> RequestNotice | None:
        found = (
            await self.session.execute(
                select(SubstitutionRequestRow, OrderItemRow, UserRow)
                .join(OrderItemRow, OrderItemRow.id == SubstitutionRequestRow.order_item_id)
                .join(OrderRow, OrderRow.id == SubstitutionRequestRow.order_id)
                .join(UserRow, UserRow.id == OrderRow.customer_id)
                .where(
                    SubstitutionRequestRow.store_id == store_id,
                    SubstitutionRequestRow.id == request_id,
                )
                .execution_options(populate_existing=True)
            )
        ).first()
        if found is None:
            return None
        request, item, user = found
        substitute = (
            await self.session.get(ProductRow, request.substitute_product_id)
            if request.substitute_product_id
            else None
        )
        return RequestNotice(
            request_id=request.id,
            store_id=store_id,
            order_id=request.order_id,
            kind=request.kind,
            status=request.status,
            product_uz=item.name_uz,
            product_ru=item.name_ru,
            substitute_uz=substitute.name_uz if substitute else None,
            substitute_ru=substitute.name_ru if substitute else None,
            unit=substitute.unit if substitute else item.unit,
            qty=request.proposed_qty,
            line_total=request.proposed_line_total,
            expires_at=request.expires_at,
            telegram_id=user.telegram_id,
            locale=user.locale,
            chat_id=request.telegram_chat_id,
            message_id=request.telegram_message_id,
            answered_at=request.answered_at,
        )

    async def set_message(
        self, store_id: str, request_id: str, chat_id: int, message_id: int
    ) -> None:
        await self.session.execute(
            update(SubstitutionRequestRow)
            .where(
                SubstitutionRequestRow.store_id == store_id,
                SubstitutionRequestRow.id == request_id,
            )
            .values(telegram_chat_id=chat_id, telegram_message_id=message_id)
            .execution_options(synchronize_session="fetch")
        )
