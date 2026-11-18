from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import datetime

from app.core.sales.entities import Sale, SaleLine, SaleProduct, SaleStatus


class InMemorySaleRepo:
    def __init__(self) -> None:
        self.catalog: dict[tuple[str, str], SaleProduct] = {}
        self.sales: dict[str, Sale] = {}
        self.sale_lines: dict[str, list[SaleLine]] = {}
        self.users: dict[str, str] = {}

    def add_product(self, store_id: str, product: SaleProduct) -> None:
        self.catalog[(store_id, product.id)] = product

    async def products(self, store_id: str, product_ids: Collection[str]) -> dict[str, SaleProduct]:
        return {
            p: self.catalog[(store_id, p)] for p in product_ids if (store_id, p) in self.catalog
        }

    async def by_client_id(self, store_id: str, client_id: str) -> Sale | None:
        for sale in self.sales.values():
            if sale.store_id == store_id and sale.client_id == client_id:
                return replace(sale)
        return None

    async def next_number(self, store_id: str) -> int:
        return 1 + max((s.number for s in self.sales.values() if s.store_id == store_id), default=0)

    async def add(self, sale: Sale, lines: Sequence[SaleLine]) -> None:
        self.sales[sale.id] = replace(sale)
        self.sale_lines[sale.id] = list(lines)

    async def get(self, store_id: str, sale_id: str, lock: bool = False) -> Sale | None:
        sale = self.sales.get(sale_id)
        return replace(sale) if sale and sale.store_id == store_id else None

    async def save(self, sale: Sale) -> None:
        self.sales[sale.id] = replace(sale)

    async def lines(self, store_id: str, sale_ids: Collection[str]) -> dict[str, list[SaleLine]]:
        return {i: list(self.sale_lines.get(i, [])) for i in sale_ids}

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]:
        return {u: self.users[u] for u in user_ids if u in self.users}

    async def list(
        self,
        store_id: str,
        start: datetime,
        end: datetime,
        cashier_id: str | None,
        status: SaleStatus | None,
    ) -> list[Sale]:
        found = [
            replace(s)
            for s in self.sales.values()
            if s.store_id == store_id
            and start <= s.completed_at < end
            and (cashier_id is None or s.cashier_id == cashier_id)
            and (status is None or s.status is status)
        ]
        return sorted(found, key=lambda s: s.number, reverse=True)
