"""A database in memory, with the same promises as the real one."""

from dataclasses import replace
from datetime import datetime
from typing import Self
from uuid import UUID

from src.domain.exceptions import EmailTakenError, NotFoundError, UsernameTakenError
from src.domain.model.notification import Notification
from src.domain.model.page import Page
from src.domain.model.restock import Restock
from src.domain.model.supplement import Supplement
from src.domain.model.token import RefreshToken
from src.domain.model.user import User
from src.domain.ports.notification_repository import NotificationRepository
from src.domain.ports.refresh_token_repository import RefreshTokenRepository
from src.domain.ports.restock_repository import RestockRepository
from src.domain.ports.supplement_repository import SupplementRepository
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.ports.user_repository import UserRepository


class InMemoryUserRepository(UserRepository):
    def __init__(self, users: dict[UUID, User]) -> None:
        self._users = users

    async def get(self, user_id: UUID) -> User | None:
        return self._users.get(user_id)

    async def lock(self, user_id: UUID) -> User:
        if user_id not in self._users:
            raise NotFoundError("User not found")
        return self._users[user_id]

    async def get_by_email(self, email: str) -> User | None:
        return next((user for user in self._users.values() if user.email == email), None)

    async def add(self, user: User) -> None:
        for other in self._users.values():
            if other.id != user.id and other.email == user.email:
                raise EmailTakenError
            if other.id != user.id and other.username.lower() == user.username.lower():
                raise UsernameTakenError
        self._users[user.id] = user

    async def update(self, user: User) -> None:
        await self.add(user)

    async def page(self, limit: int, offset: int) -> Page[User]:
        users = sorted(self._users.values(), key=lambda user: user.username.lower())
        return Page(users[offset : offset + limit], len(users))

    async def delete(self, user_id: UUID) -> None:
        self._users.pop(user_id, None)


class InMemoryRefreshTokenRepository(RefreshTokenRepository):
    """Forgets the revoked tokens, which cannot be used any more."""

    def __init__(self, tokens: dict[str, RefreshToken]) -> None:
        self._tokens = tokens

    async def add(self, token: RefreshToken) -> None:
        self._tokens[token.token_hash] = token

    async def revoke(self, token_hash: str, now: datetime) -> UUID | None:
        token = self._tokens.pop(token_hash, None)
        return token.user_id if token is not None and token.expires_at > now else None

    async def revoke_all(self, user_id: UUID, now: datetime) -> None:
        self._delete({t.token_hash for t in self._tokens.values() if t.user_id == user_id})

    async def delete_expired(self, user_id: UUID, now: datetime) -> None:
        self._delete(
            {
                token.token_hash
                for token in self._tokens.values()
                if token.user_id == user_id and token.expires_at <= now
            }
        )

    def _delete(self, hashes: set[str]) -> None:
        for token_hash in hashes:
            del self._tokens[token_hash]


class InMemorySupplementRepository(SupplementRepository):
    def __init__(
        self,
        supplements: dict[UUID, Supplement],
        users: dict[UUID, User],
        restocks: dict[UUID, Restock],
        notifications: dict[UUID, Notification],
    ) -> None:
        self._supplements = supplements
        self._users = users
        self._restocks = restocks
        self._notifications = notifications

    async def get(self, supplement_id: UUID) -> Supplement | None:
        return self._supplements.get(supplement_id)

    async def lock(self, supplement_id: UUID) -> Supplement:
        if supplement_id not in self._supplements:
            raise NotFoundError("Supplement not found")
        return self._supplements[supplement_id]

    async def of_owner(self, owner_id: UUID) -> list[Supplement]:
        return [each for each in self._supplements.values() if each.owner_id == owner_id]

    async def with_reminders(self) -> list[Supplement]:
        return [
            each
            for each in self._supplements.values()
            if self._users[each.owner_id].restock_reminders_enabled
        ]

    async def add(self, supplement: Supplement) -> None:
        self._supplements[supplement.id] = supplement

    async def update(self, supplement: Supplement) -> None:
        self._supplements[supplement.id] = supplement

    async def delete(self, supplement_id: UUID) -> None:
        self._supplements.pop(supplement_id, None)
        for restock in list(self._restocks.values()):
            if restock.supplement_id == supplement_id:
                del self._restocks[restock.id]
        for notification in list(self._notifications.values()):
            if notification.supplement_id == supplement_id:
                del self._notifications[notification.id]


class InMemoryRestockRepository(RestockRepository):
    def __init__(self, restocks: dict[UUID, Restock], supplements: dict[UUID, Supplement]) -> None:
        self._restocks = restocks
        self._supplements = supplements

    async def lock(self, restock_id: UUID) -> Restock:
        if restock_id not in self._restocks:
            raise NotFoundError("Restock not found")
        return self._restocks[restock_id]

    async def of_supplement(self, supplement_id: UUID) -> list[Restock]:
        return self._latest_first({supplement_id})

    async def of_owner(self, owner_id: UUID) -> list[Restock]:
        return self._latest_first(
            {each.id for each in self._supplements.values() if each.owner_id == owner_id}
        )

    def _latest_first(self, supplement_ids: set[UUID]) -> list[Restock]:
        return sorted(
            (each for each in self._restocks.values() if each.supplement_id in supplement_ids),
            key=lambda restock: (restock.purchased_on, restock.created_at),
            reverse=True,
        )

    async def add(self, restock: Restock) -> None:
        self._restocks[restock.id] = restock

    async def mark_reminded(self, restock_id: UUID, now: datetime) -> bool:
        restock = self._restocks.get(restock_id)
        if restock is None or restock.reminded_at is not None:
            return False
        self._restocks[restock_id] = replace(restock, reminded_at=now)
        return True

    async def delete(self, restock_id: UUID) -> None:
        self._restocks.pop(restock_id, None)


class InMemoryNotificationRepository(NotificationRepository):
    def __init__(self, notifications: dict[UUID, Notification]) -> None:
        self._notifications = notifications

    async def lock(self, notification_id: UUID) -> Notification:
        if notification_id not in self._notifications:
            raise NotFoundError("Notification not found")
        return self._notifications[notification_id]

    async def page(
        self, user_id: UUID, *, unread_only: bool, limit: int, offset: int
    ) -> Page[Notification]:
        found = sorted(
            (
                each
                for each in self._notifications.values()
                if each.user_id == user_id and not (unread_only and each.read_at)
            ),
            key=lambda notification: notification.created_at,
            reverse=True,
        )
        return Page(found[offset : offset + limit], len(found))

    async def count_unread(self, user_id: UUID) -> int:
        return (await self.page(user_id, unread_only=True, limit=0, offset=0)).total

    async def add(self, notification: Notification) -> None:
        self._notifications[notification.id] = notification

    async def update(self, notification: Notification) -> None:
        self._notifications[notification.id] = notification

    async def delete(self, notification_id: UUID) -> None:
        self._notifications.pop(notification_id, None)


class InMemoryUnitOfWork(UnitOfWork):
    """Forgets everything that is not committed."""

    def __init__(self) -> None:
        self.saved_users: dict[UUID, User] = {}
        self.saved_tokens: dict[str, RefreshToken] = {}
        self.saved_supplements: dict[UUID, Supplement] = {}
        self.saved_restocks: dict[UUID, Restock] = {}
        self.saved_notifications: dict[UUID, Notification] = {}

    async def __aenter__(self) -> Self:
        self._users, self._tokens = dict(self.saved_users), dict(self.saved_tokens)
        self._supplements = dict(self.saved_supplements)
        self._restocks = dict(self.saved_restocks)
        self._notifications = dict(self.saved_notifications)
        self.users = InMemoryUserRepository(self._users)
        self.refresh_tokens = InMemoryRefreshTokenRepository(self._tokens)
        self.supplements = InMemorySupplementRepository(
            self._supplements, self._users, self._restocks, self._notifications
        )
        self.restocks = InMemoryRestockRepository(self._restocks, self._supplements)
        self.notifications = InMemoryNotificationRepository(self._notifications)
        return self

    async def __aexit__(self, *error: object) -> None: ...

    async def commit(self) -> None:
        self.saved_users, self.saved_tokens = self._users, self._tokens
        self.saved_supplements = self._supplements
        self.saved_restocks = self._restocks
        self.saved_notifications = self._notifications
