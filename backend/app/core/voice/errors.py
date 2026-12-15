from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed


class VoiceTooLong(ValidationFailed):
    code = "voice.too_long"
    default_message = "The voice message is too long."


class VoiceTooLarge(ValidationFailed):
    code = "voice.too_large"
    default_message = "The voice message file is too large."


class VoiceRequestNotFound(NotFound):
    code = "voice.not_found"
    default_message = "Voice request not found."


class VoiceAccountInactive(Forbidden):
    code = "voice.account_inactive"
    default_message = "This account is not active."


class VoiceTooMany(Conflict):
    code = "voice.too_many"
    status = 429
    default_message = "Too many voice messages in the last hour."


class TextOrderTooLong(ValidationFailed):
    code = "voice.text_too_long"
    default_message = "The message is too long."


class TextOrderTooShort(ValidationFailed):
    code = "voice.text_too_short"
    default_message = "The message is too short."


class TextOrdersOff(Conflict):
    code = "voice.text_orders_off"
    default_message = "Typed orders are switched off."


class TextOrderAcknowledgement(Conflict):
    code = "voice.text_acknowledgement"
    default_message = "The message is only an acknowledgement."

    def __init__(self, locale: str, open_proposal: bool) -> None:
        super().__init__(fields={"open_proposal": str(open_proposal).lower()})
        self.locale = locale
        self.open_proposal = open_proposal


class VoiceAppOff(Conflict):
    code = "voice.app_disabled"
    default_message = "Voice orders in the app are switched off."


class VoiceOrdersOff(Conflict):
    code = "voice.orders_off"
    default_message = "Voice orders are switched off."


class VoiceBadFormat(ValidationFailed):
    code = "voice.bad_format"
    default_message = "This audio format is not supported."


class VoiceTooShort(ValidationFailed):
    code = "voice.too_short"
    default_message = "The recording is too short."


class VoiceAudioInvalid(ValidationFailed):
    code = "voice.audio_invalid"
    default_message = "The audio file does not match its format."


class VoiceIdempotencyInvalid(ValidationFailed):
    code = "voice.idempotency_invalid"
    default_message = "The Idempotency-Key header is too long."
