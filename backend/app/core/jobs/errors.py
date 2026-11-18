from app.core.errors import DomainError


class UnknownJobKind(DomainError):
    code = "jobs.unknown_kind"
    status = 422
    default_message = "This job kind is not registered."


class JobHandlerNotWired(DomainError):
    code = "jobs.handler_not_wired"
    status = 500
    default_message = "This job kind has no handler in this process."
