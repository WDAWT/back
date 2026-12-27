from abc import ABC, abstractmethod
from collections.abc import Collection
from uuid import UUID

from src.domain.model.page import Page
from src.domain.model.user import Profile, User


class UserRepository(ABC):
    @abstractmethod
    async def get(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    async def lock(self, user_id: UUID) -> User:
        """Reads a user in order to change it.

        Nobody else can change it before the end of the transaction, so two simultaneous changes
        cannot overwrite each other. Raises `NotFoundError`.
        """

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    async def get_by_username(self, username: str) -> User | None:
        """Whatever the case."""

    @abstractmethod
    async def get_all(self, user_ids: Collection[UUID]) -> list[User]:
        """In no particular order. Those that do not exist are left out."""

    @abstractmethod
    async def profile(self, user_id: UUID) -> Profile | None: ...

    @abstractmethod
    async def page(self, limit: int, offset: int) -> Page[Profile]:
        """At most `limit` profiles after skipping `offset`.

        Sorted by username, whatever the case.
        """

    @abstractmethod
    async def with_restock_emails(self) -> list[UUID]:
        """Those who want an e-mail when it is time to buy more, from the oldest account."""

    @abstractmethod
    async def add(self, user: User) -> None:
        """Raises `EmailTakenError` or `UsernameTakenError`, whatever the case of the username."""

    @abstractmethod
    async def update(self, user: User) -> None:
        """Only after `lock`. Raises the same errors as `add`."""

    @abstractmethod
    async def delete(self, user_id: UUID) -> None:
        """Deletes everything that depends on the user too, except the images."""
