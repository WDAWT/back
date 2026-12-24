import asyncio

from pwdlib import PasswordHash

from src.domain.ports.password_hasher import PasswordHasher


class Argon2PasswordHasher(PasswordHasher):
    """Each computation takes 64 MB of memory and runs in a thread, to leave the API available."""

    def __init__(self) -> None:
        self._argon2 = PasswordHash.recommended()

    async def hash(self, password: str) -> str:
        return await asyncio.to_thread(self._argon2.hash, password)

    async def verify(self, password: str, password_hash: str) -> bool:
        return await asyncio.to_thread(self._argon2.verify, password, password_hash)
