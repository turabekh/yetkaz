from app.core.errors import Conflict, DomainError, Forbidden, NotFound, ValidationFailed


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


class OrderCustomersOnly(Forbidden):
    code = "order.customers_only"
    default_message = "Only customers can place orders."


class OrderImpersonationBlocked(Forbidden):
    code = "order.impersonation_blocked"
    default_message = "Orders cannot be placed while acting as a customer."


class OrderCartEmpty(Conflict):
    code = "order.cart_empty"
    default_message = "The cart is empty."


class OrderLinesUnavailable(Conflict):
    code = "order.lines_unavailable"
    default_message = "Some products in the cart are not available."


class OrderOutsideZones(ValidationFailed):
    code = "order.outside_zones"
    default_message = "This address is outside the delivery zones."


class OrderBelowMinimum(ValidationFailed):
    code = "order.below_minimum"
    default_message = "The order total is below the minimum."


class OrderTotalChanged(Conflict):
    code = "order.total_changed"
    default_message = "The order total has changed. Please confirm the new total."


class OrderInsufficientStock(Conflict):
    code = "order.insufficient_stock"
    default_message = "There is not enough stock for some products."


class OrderPaymentInvalid(ValidationFailed):
    code = "order.payment_invalid"
    default_message = "This payment method is not available."


class OrderNotFound(NotFound):
    code = "order.not_found"
    default_message = "Order not found."


class OrderingPaused(DomainError):
    code = "order.ordering_paused"
    status = 503
    default_message = "Ordering is paused for now."


class OrderIllegalTransition(Conflict):
    code = "order.illegal_transition"
    default_message = "This change is not possible from the current status."


class OrderTransitionForbidden(Forbidden):
    code = "order.transition_forbidden"
    default_message = "Your role cannot make this change."


class OrderReasonRequired(ValidationFailed):
    code = "order.reason_required"
    default_message = "A reason of 5 to 500 characters is required."


class OrderCannotCancel(Conflict):
    code = "order.cannot_cancel"
    default_message = "The order can no longer be cancelled; call the store."


class OrderReasonInvalid(ValidationFailed):
    code = "order.reason_invalid"
    default_message = "The reason is too long."


class OrderPrepaymentRequired(ValidationFailed):
    code = "order.prepayment_required"
    default_message = "This address is served by Yandex; pay by transfer."


class ChatTextInvalid(ValidationFailed):
    code = "chat.text_invalid"
    default_message = "A message must have 1 to 1000 characters."


class ChatDisabled(Conflict):
    code = "chat.disabled"
    default_message = "Order chat is switched off."


class ChatClosed(Conflict):
    code = "chat.closed"
    default_message = "This order's chat is closed."


class ChatTooMany(DomainError):
    code = "chat.too_many"
    status = 429
    default_message = "Too many messages. Try again in a few minutes."


class ChatForbidden(Forbidden):
    code = "chat.forbidden"
    default_message = "Your role cannot use order chat."


class ChatAudioInvalid(ValidationFailed):
    code = "chat.audio_invalid"
    default_message = "A voice message must be supported audio of 0.5 to 60 seconds."


class ChatAudioNotFound(NotFound):
    code = "chat.audio_not_found"
    default_message = "Voice message not found."
