from collections.abc import Collection
from typing import ClassVar
from uuid import UUID

from sqlalchemy import ScalarSelect, Select, func, select

from src.adapters.sqlalchemy.models import DietDayRow, MealRow, SupplementRow, UserRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.exceptions import EmailTakenError, UsernameTakenError
from src.domain.model.email import Language
from src.domain.model.page import Page
from src.domain.model.user import HealthFrequency, Profile, Role, User
from src.domain.ports.user_repository import UserRepository


def _count(row_type: type[SupplementRow | MealRow | DietDayRow]) -> ScalarSelect[int]:
    """How many of them each user of the query has."""
    return (
        select(func.count())
        .select_from(row_type)
        .where(row_type.owner_id == UserRow.id)
        .correlate(UserRow)
        .scalar_subquery()
    )


# The numbers come with the users, so a page takes the same queries whatever its length.
_PROFILES = select(UserRow, _count(SupplementRow), _count(MealRow), _count(DietDayRow))


class SqlAlchemyUserRepository(SqlAlchemyRepository[User, UserRow], UserRepository):
    row_type = UserRow
    not_found = "User not found"
    conflicts: ClassVar = {
        "uq_users_email": EmailTakenError,
        "uq_users_username": UsernameTakenError,
    }

    async def get_by_email(self, email: str) -> User | None:
        row = await self._session.scalar(select(UserRow).where(UserRow.email == email))
        return None if row is None else self._to_entity(row)

    async def get_by_username(self, username: str) -> User | None:
        row = await self._session.scalar(
            select(UserRow).where(func.lower(UserRow.username) == func.lower(username))
        )
        return None if row is None else self._to_entity(row)

    async def get_all(self, user_ids: Collection[UUID]) -> list[User]:
        rows = await self._session.scalars(select(UserRow).where(UserRow.id.in_(user_ids)))
        return [self._to_entity(row) for row in rows]

    async def profile(self, user_id: UUID) -> Profile | None:
        found = await self._read_profiles(_PROFILES.where(UserRow.id == user_id))
        return found[0] if found else None

    async def page(self, limit: int, offset: int) -> Page[Profile]:
        # Two users cannot have the same lowercase name, so the order never changes between pages.
        profiles = await self._read_profiles(
            _PROFILES.order_by(func.lower(UserRow.username)).limit(limit).offset(offset)
        )
        total = await self._session.execute(select(func.count()).select_from(UserRow))
        return Page(profiles, total.scalar_one())

    async def with_restock_emails(self) -> list[UUID]:
        found = await self._session.scalars(
            select(UserRow.id)
            .where(UserRow.restock_emails_enabled)
            .order_by(UserRow.created_at, UserRow.id)
        )
        return list(found)

    async def _read_profiles(self, statement: Select[UserRow, int, int, int]) -> list[Profile]:
        return [
            Profile(self._to_entity(user), supplements, meals, diet_days)
            for user, supplements, meals, diet_days in await self._session.execute(statement)
        ]

    def _to_row(self, entity: User) -> UserRow:
        return UserRow(
            id=entity.id,
            email=entity.email,
            username=entity.username,
            password_hash=entity.password_hash,
            roles=sorted(entity.roles),
            avatar_key=entity.avatar_key,
            background_key=entity.background_key,
            restock_reminders_enabled=entity.restock_reminders_enabled,
            health_frequency=entity.health_frequency,
            health_shared=entity.health_shared,
            restock_emails_enabled=entity.restock_emails_enabled,
            restock_email_days=entity.restock_email_days,
            language=entity.language,
            email_verified_at=entity.email_verified_at,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    def _to_entity(self, row: UserRow) -> User:
        return to_user(row)


def to_user(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        username=row.username,
        password_hash=row.password_hash,
        roles=frozenset(Role(role) for role in row.roles),
        avatar_key=row.avatar_key,
        background_key=row.background_key,
        restock_reminders_enabled=row.restock_reminders_enabled,
        health_frequency=HealthFrequency(row.health_frequency),
        health_shared=row.health_shared,
        restock_emails_enabled=row.restock_emails_enabled,
        restock_email_days=row.restock_email_days,
        language=Language(row.language),
        email_verified_at=row.email_verified_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
