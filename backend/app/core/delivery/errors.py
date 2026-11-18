from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed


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
