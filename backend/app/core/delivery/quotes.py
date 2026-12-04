from dataclasses import dataclass

from app.core.accounts.addresses import Address, AddressService
from app.core.delivery.errors import DeliveryNoAddress, DeliveryOutside
from app.core.delivery.prepayment import requires_prepayment
from app.core.delivery.zones import DeliveryQuote, DeliveryZone, DeliveryZoneService
from app.core.orders.cart import CartOwner, CartService


@dataclass(frozen=True)
class CartDelivery:
    address: Address
    subtotal: int
    quote: DeliveryQuote | None
    outside_code: str | None = None
    requires_prepayment: bool = False

    @property
    def deliverable(self) -> bool:
        return self.quote is not None

    @property
    def total(self) -> int | None:
        return self.subtotal + self.quote.fee if self.quote else None


@dataclass
class CartDeliveryService:
    zones: DeliveryZoneService
    addresses: AddressService
    cart: CartService

    async def address(self, owner: CartOwner, address_id: str | None) -> Address:
        user = await self.addresses.customer(owner.user_id or "")
        if address_id is not None:
            return await self.addresses.owned(user, address_id)
        saved = await self.addresses.addresses.list(user.store_id, user.id)
        chosen = next((a for a in saved if a.is_default), saved[0] if saved else None)
        if chosen is None:
            raise DeliveryNoAddress()
        return chosen

    async def for_cart(self, owner: CartOwner, address_id: str | None) -> CartDelivery:
        address = await self.address(owner, address_id)
        view = await self.cart.get(owner)
        try:
            quote = await self.zones.quote(
                address.store_id, address.lat, address.lng, view.subtotal
            )
        except DeliveryOutside as outside:
            return CartDelivery(address, view.subtotal, None, outside.code)
        prepay = await requires_prepayment(self.zones.settings, address.store_id, quote.zone)
        return CartDelivery(address, view.subtotal, quote, requires_prepayment=prepay)

    async def public_zones(self) -> tuple[list[DeliveryZone], int]:
        store_id = await self.cart.store_id()
        return await self.zones.active(store_id), await self.zones.global_free_from(store_id)
