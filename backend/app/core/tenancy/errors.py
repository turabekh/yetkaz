from app.core.errors import DomainError


class UnknownHost(DomainError):
    code = "tenant.unknown_host"
    status = 404
    default_message = "No shop is served on this address."
