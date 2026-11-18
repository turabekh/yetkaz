import asyncio

from argon2 import PasswordHasher as Argon2PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError


class Argon2Hasher:
    def __init__(self) -> None:
        self.argon2 = Argon2PasswordHasher()

    async def hash(self, password: str) -> str:
        return await asyncio.to_thread(self.argon2.hash, password)

    async def verify(self, password_hash: str, password: str) -> bool:
        return await asyncio.to_thread(self.verify_now, password_hash, password)

    def verify_now(self, password_hash: str, password: str) -> bool:
        try:
            return self.argon2.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False
