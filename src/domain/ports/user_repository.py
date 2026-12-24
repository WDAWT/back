from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.model.user import User


class UserRepository(ABC):
    @abstractmethod
    async def get(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    async def add(self, user: User) -> None:
        """Raises `EmailTakenError` or `UsernameTakenError`, whatever the case of the username."""

    @abstractmethod
    async def update(self, user: User) -> None:
        """Raises the same errors as `add`."""
