from app.core.errors import Conflict, DomainError, Forbidden, NotFound, ValidationFailed


class DeliveryZoneNotFound(NotFound):
    code = "delivery.zone_not_found"
    default_message = "Delivery zone not found."


class DeliveryZoneNameTaken(Conflict):
    code = "delivery.zone_name_taken"
    default_message = "A delivery zone with this name already exists."


class DeliveryZoneInvalid(ValidationFailed):
    code = "delivery.zone_invalid"
    default_message = "Some zone fields are invalid."


class DeliveryOutside(ValidationFailed):
    code = "delivery.outside_zones"
    default_message = "We do not deliver to this address yet."


class DeliveryNoAddress(Conflict):
    code = "delivery.no_address"
    default_message = "Add a delivery address first."


class DeliveryCustomersOnly(Forbidden):
    code = "delivery.customers_only"
    default_message = "Only customers get delivery quotes."


class DeliveryNotFound(NotFound):
    code = "delivery.not_found"
    default_message = "Delivery not found."


class DeliveryForbidden(Forbidden):
    code = "delivery.forbidden"
    default_message = "Only an operator or admin can assign couriers."


class DeliveryCourierInvalid(ValidationFailed):
    code = "delivery.courier_invalid"
    default_message = "Choose an active courier."


class DeliverySelfDeliveryDisabled(Conflict):
    code = "delivery.self_delivery_disabled"
    default_message = "Staff cannot take deliveries themselves in this store."


class DeliveryPickerAssignDisabled(Conflict):
    code = "delivery.picker_assign_disabled"
    default_message = "Pickers cannot send orders to a courier in this store."


class DeliveryOrderNotReady(Conflict):
    code = "delivery.order_not_ready"
    default_message = "Only packed orders or failed deliveries can be given to a courier."


class DeliveryAlreadyPickedUp(Conflict):
    code = "delivery.already_picked_up"
    default_message = "The courier already has this order; record the outcome first."


class DeliveryAlreadyAssigned(Conflict):
    code = "delivery.already_assigned"
    default_message = "This order already has an active delivery."


class DeliveryIllegalState(Conflict):
    code = "delivery.illegal_state"
    default_message = "This delivery cannot do that now."


class DeliveryCashInvalid(ValidationFailed):
    code = "delivery.cash_invalid"
    default_message = "Enter the cash collected as whole so\u2018m."


class DeliveryProblemInvalid(ValidationFailed):
    code = "delivery.problem_invalid"
    default_message = "Choose a problem reason."


class DeliveryPrepaymentRequired(Conflict):
    code = "delivery.prepayment_required"
    default_message = "Yandex orders must be paid by transfer before they are handed over."


class DeliveryTrackingInvalid(ValidationFailed):
    code = "delivery.tracking_invalid"
    default_message = "Paste an https Yandex tracking link."


class DeliveryYandexDisabled(Conflict):
    code = "delivery.yandex_disabled"
    default_message = "Yandex delivery is turned off."


class DeliveryYandexApiUnavailable(Conflict):
    code = "delivery.yandex_api_unavailable"
    default_message = "Yandex API mode is not available yet; use manual mode."


class DeliveryWrongProvider(Conflict):
    code = "delivery.wrong_provider"
    default_message = "This delivery is not handled by Yandex."


class DeliveryYandexLocationMissing(Conflict):
    code = "delivery.yandex_location_missing"
    default_message = "Store or customer coordinates are missing; Yandex needs both."


class DeliveryYandexApiManaged(Conflict):
    code = "delivery.yandex_api_managed"
    default_message = "Yandex updates this delivery itself."


class DeliveryOutsideInvalid(ValidationFailed):
    code = "delivery.outside_invalid"
    default_message = "Enter the driver's name and a valid phone number."


class DeliveryLinkInvalid(NotFound):
    code = "delivery.link_invalid"
    default_message = "This delivery link is not valid any more."


class DeliveryLinkThrottled(DomainError):
    code = "delivery.link_throttled"
    status = 429
    default_message = "Too many requests. Try again in a minute."
