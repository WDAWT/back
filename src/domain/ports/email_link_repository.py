from abc import ABC, abstractmethod
from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from src.domain.model.email_link import EmailLink, LinkPurpose


class EmailLinkRepository(ABC):
    """Lock the user before writing: two requests about the same links then follow each other."""

    @abstractmethod
    async def add(self, link: EmailLink) -> None: ...

    @abstractmethod
    async def find_user(self, token_hash: str, purpose: LinkPurpose, now: datetime) -> UUID | None:
        """Whose link it is, or None if it is unknown, expired, revoked or for another purpose."""

    @abstractmethod
    async def revoke(self, token_hash: str, now: datetime) -> bool:
        """Returns False if the link is expired or already revoked."""

    @abstractmethod
    async def revoke_all(
        self, user_id: UUID, purposes: Collection[LinkPurpose], now: datetime
    ) -> None: ...

    @abstractmethod
    async def count_since(self, user_id: UUID, moment: datetime) -> int:
        """How many links were created after this moment, those already used included."""

    @abstractmethod
    async def delete_until(self, user_id: UUID, moment: datetime) -> None:
        """Deletes those created at this moment or before."""
