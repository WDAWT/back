from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from src.domain.model.token import RefreshToken


class RefreshTokenRepository(ABC):
    """Lock the user before adding a token, otherwise it can survive the logout of every device."""

    @abstractmethod
    async def add(self, token: RefreshToken) -> None: ...

    @abstractmethod
    async def find_user(self, token_hash: str, now: datetime) -> UUID | None:
        """Whose token it is, or None if it is unknown, expired or revoked."""

    @abstractmethod
    async def revoke(self, token_hash: str, now: datetime) -> bool:
        """Returns False if the token is unknown, expired or already revoked.

        When two requests send the same token together, only one of them gets True.
        """

    @abstractmethod
    async def revoke_all(self, user_id: UUID, now: datetime) -> None: ...

    @abstractmethod
    async def delete_expired(self, user_id: UUID, now: datetime) -> None: ...
