from app.core.errors import Conflict, DomainError, Forbidden, NotFound, ValidationFailed


class InvalidCredentials(DomainError):
    code = "auth.invalid_credentials"
    status = 401
    default_message = "Username or password is wrong."
    # AI-CONTEXT: keep_changes commits the auth.login_failed audit row before the 401.
    keep_changes = True


class NotSignedIn(DomainError):
    code = "auth.not_signed_in"
    status = 401
    default_message = "Sign in first."


class SessionExpired(DomainError):
    code = "auth.session_expired"
    status = 401
    default_message = "The session has expired. Sign in again."


class RefreshTokenReplayed(SessionExpired):
    # AI-CONTEXT: keep_changes makes the unit of work commit the family revocation before the 401.
    keep_changes = True


class TooManyAttempts(DomainError):
    code = "auth.too_many_attempts"
    status = 429
    default_message = "Too many failed sign-in attempts. Try again later."


class ForbiddenRole(Forbidden):
    code = "auth.forbidden_role"
    default_message = "Your role does not allow this."


class PasswordTooShort(ValidationFailed):
    code = "auth.password_too_short"
    default_message = "The password must have at least 12 characters."

    def __init__(self) -> None:
        super().__init__(fields={"password": "too_short"})


class StoreNotConfigured(DomainError):
    code = "auth.store_not_configured"
    status = 503
    default_message = "The store has not been set up yet."


class StaffNotFound(NotFound):
    code = "staff.not_found"
    default_message = "This staff member does not exist."


class UsernameTaken(Conflict):
    code = "staff.username_taken"
    default_message = "This username is already used."

    def __init__(self) -> None:
        super().__init__(fields={"username": "taken"})


class InvalidUsername(ValidationFailed):
    code = "staff.invalid_username"
    default_message = "Use 3 to 32 characters: letters a-z, digits, dot, dash or underscore."

    def __init__(self) -> None:
        super().__init__(fields={"username": "invalid"})


class NoRoles(ValidationFailed):
    code = "staff.no_roles"
    default_message = "Choose at least one role."

    def __init__(self) -> None:
        super().__init__(fields={"roles": "required"})


class ForbiddenTarget(Forbidden):
    code = "staff.forbidden_target"
    default_message = "Only an owner can manage owners or grant the owner role."


class LastOwner(Conflict):
    code = "staff.last_owner"
    default_message = "The store must keep at least one active owner."


class SelfChange(Conflict):
    code = "staff.self_change"
    default_message = "You cannot deactivate yourself or remove your own owner or admin role."
