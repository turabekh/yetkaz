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


class ImpersonationNotAllowed(Forbidden):
    code = "impersonation.not_allowed"
    default_message = "Only an owner or an admin can view the app as another user."


class ImpersonationSelf(Conflict):
    code = "impersonation.self"
    default_message = "You cannot view the app as yourself."


class ImpersonationOwnerTarget(Forbidden):
    code = "impersonation.owner_target"
    default_message = "Only an owner can view the app as an owner."


class ImpersonationInactiveTarget(Conflict):
    code = "impersonation.inactive_target"
    default_message = "This user is deactivated."


class ImpersonationAlreadyActive(Conflict):
    code = "impersonation.already_active"
    default_message = "Stop viewing as the current user first."


class ImpersonationNotActive(Conflict):
    code = "impersonation.not_active"
    default_message = "You are not viewing the app as another user."


class ImpersonationEnded(Conflict):
    code = "impersonation.ended"
    default_message = "Viewing as another user has ended."


class ImpersonationBlocked(Forbidden):
    code = "impersonation.blocked"
    default_message = "This action is not allowed while viewing as another user."


class PhoneInvalid(ValidationFailed):
    code = "account.phone_invalid"
    default_message = "Enter an Uzbek phone number: +998 and 9 digits."

    def __init__(self) -> None:
        super().__init__(fields={"phone": "invalid"})


class PhoneTaken(Conflict):
    code = "account.phone_taken"
    default_message = "An account with this phone number already exists."

    def __init__(self) -> None:
        super().__init__(fields={"phone": "taken"})


class PasswordWeak(ValidationFailed):
    code = "account.password_weak"
    default_message = "The password must have 8 to 128 characters."

    def __init__(self) -> None:
        super().__init__(fields={"password": "weak"})


class TelegramInitDataInvalid(DomainError):
    code = "telegram.init_data_invalid"
    status = 401
    default_message = "Telegram sign-in data is invalid or expired."


class TelegramNotConfigured(DomainError):
    code = "telegram.not_configured"
    status = 503
    default_message = "Telegram is not configured for this store."


class TelegramLinkInvalid(DomainError):
    code = "telegram.link_invalid"
    status = 400
    default_message = "This link code is not valid."


class TelegramLinkExpired(DomainError):
    code = "telegram.link_expired"
    status = 400
    default_message = "This link code has expired. Ask for a new one."


class TelegramAccountTaken(Conflict):
    code = "telegram.account_taken"
    default_message = "This Telegram account is already signed up. Try again."
