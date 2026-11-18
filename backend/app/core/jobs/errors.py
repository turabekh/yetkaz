from app.core.errors import DomainError


class UnknownJobKind(DomainError):
    code = "jobs.unknown_kind"
    status = 422
    default_message = "This job kind is not registered."
