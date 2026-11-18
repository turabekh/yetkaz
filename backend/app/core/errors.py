from collections.abc import Mapping


class DomainError(Exception):
    code = "domain.error"
    status = 400
    default_message = "The request could not be completed."
    keep_changes = False

    def __init__(
        self,
        code: str | None = None,
        message: str | None = None,
        fields: Mapping[str, str] | None = None,
    ) -> None:
        self.code = code or type(self).code
        self.message = message or type(self).default_message
        self.fields = dict(fields) if fields else None
        super().__init__(self.code)


class NotFound(DomainError):
    code = "not_found"
    status = 404
    default_message = "Not found."


class Conflict(DomainError):
    code = "conflict"
    status = 409
    default_message = "The request conflicts with the current state."


class Forbidden(DomainError):
    code = "forbidden"
    status = 403
    default_message = "You are not allowed to do this."


class ValidationFailed(DomainError):
    code = "validation.failed"
    status = 422
    default_message = "Some fields are invalid."
