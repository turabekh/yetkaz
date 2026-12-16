import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CONTEXT_LABEL = b"yetkaz.shop-secrets.v1"


class FernetSecretCipher:
    def __init__(self, secret_key: str) -> None:
        if not secret_key:
            raise ValueError("a secret key is required to store shop secrets")
        derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=CONTEXT_LABEL).derive(
            secret_key.encode()
        )
        self.fernet = Fernet(base64.urlsafe_b64encode(derived))

    def encrypt(self, plain: str) -> str:
        return self.fernet.encrypt(plain.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self.fernet.decrypt(token.encode()).decode()
        except (InvalidToken, UnicodeError) as exc:
            raise ValueError("stored secret failed authentication") from exc
