from app.core.errors import NotFound, ValidationFailed


class UnknownSetting(NotFound):
    code = "settings.unknown_key"
    default_message = "This setting does not exist."

    def __init__(self, key: str) -> None:
        super().__init__(fields={key: "unknown_key"})


class SettingInvalid(ValidationFailed):
    reason = "invalid"

    def __init__(self, key: str) -> None:
        super().__init__(fields={key: type(self).reason})


class InvalidType(SettingInvalid):
    code = "settings.invalid_type"
    default_message = "The value has the wrong type."
    reason = "invalid_type"


class OutOfRange(SettingInvalid):
    code = "settings.out_of_range"
    default_message = "The value is outside the allowed range."
    reason = "out_of_range"


class NotAnOption(SettingInvalid):
    code = "settings.not_an_option"
    default_message = "The value is not one of the allowed options."
    reason = "not_an_option"


class SecretReadOnly(SettingInvalid):
    code = "settings.secret_read_only"
    default_message = "Secrets are set in the environment and cannot be changed here."
    reason = "secret_read_only"


class EnvOnly(SettingInvalid):
    code = "settings.env_only"
    default_message = "This value is set in the environment and cannot be changed here."
    reason = "env_only"


class InvalidValue(SettingInvalid):
    code = "settings.invalid"
    default_message = "The value does not have the expected shape."
    reason = "invalid"
