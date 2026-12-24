from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from src.domain.model.token import RefreshToken


class RefreshTokenRepository(ABC):
    @abstractmethod
    async def add(self, token: RefreshToken) -> None: ...

    @abstractmethod
    async def revoke(self, token_hash: str, now: datetime) -> UUID | None:
        """Returns the id of the user, or None if the token is unknown, expired or already revoked.

        When two requests send the same token together, only one of them gets the user.
        """

    @abstractmethod
    async def revoke_all(self, user_id: UUID, now: datetime) -> None: ...

    @abstractmethod
    async def delete_expired(self, user_id: UUID, now: datetime) -> None: ...
