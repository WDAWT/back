from src.domain.ports.password_hasher import PasswordHasher


class FakePasswordHasher(PasswordHasher):
    """Instant, and counts the computations: with the real one, each of them takes time."""

    def __init__(self) -> None:
        self.computations = 0

    async def hash(self, password: str) -> str:
        self.computations += 1
        return f"hash of {password}"

    async def verify(self, password: str, password_hash: str) -> bool:
        return await self.hash(password) == password_hash
