from abc import ABC, abstractmethod


class PasswordHasher(ABC):
    """Slow on purpose, so that stolen hashes cannot be guessed quickly."""

    @abstractmethod
    async def hash(self, password: str) -> str: ...

    @abstractmethod
    async def verify(self, password: str, password_hash: str) -> bool:
        """Takes as long as `hash`."""
