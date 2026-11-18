from app.core.errors import DomainError, Forbidden, ValidationFailed


class CartCustomersOnly(Forbidden):
    code = "cart.customers_only"
    default_message = "Only customers have a cart."


class CartQtyStep(ValidationFailed):
    code = "cart.qty_step"
    default_message = "The quantity must be a multiple of the product step."


class CartQtyTooLarge(ValidationFailed):
    code = "cart.qty_too_large"
    default_message = "The quantity is larger than allowed for one line."


class CartTooManyLines(ValidationFailed):
    code = "cart.too_many_lines"
    default_message = "The cart has too many lines."


class CartProductUnavailable(ValidationFailed):
    code = "cart.product_unavailable"
    default_message = "This product is not available."


class CartProductOutOfStock(ValidationFailed):
    code = "cart.product_out_of_stock"
    default_message = "This product is out of stock."


class CartTooManyWrites(DomainError):
    code = "cart.too_many_writes"
    status = 429
    default_message = "Too many cart changes. Try again in a minute."
