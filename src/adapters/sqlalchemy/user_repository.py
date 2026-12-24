from typing import ClassVar

from sqlalchemy import func, select

from src.adapters.sqlalchemy.models import UserRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.exceptions import EmailTakenError, UsernameTakenError
from src.domain.model.page import Page
from src.domain.model.user import Role, User
from src.domain.ports.user_repository import UserRepository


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

    async def page(self, limit: int, offset: int) -> Page[User]:
        # Two users cannot have the same lowercase name, so the order never changes between pages.
        rows = await self._session.scalars(
            select(UserRow).order_by(func.lower(UserRow.username)).limit(limit).offset(offset)
        )
        total = await self._session.execute(select(func.count()).select_from(UserRow))
        return Page([self._to_entity(row) for row in rows], total.scalar_one())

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
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    def _to_entity(self, row: UserRow) -> User:
        return User(
            id=row.id,
            email=row.email,
            username=row.username,
            password_hash=row.password_hash,
            roles=frozenset(Role(role) for role in row.roles),
            avatar_key=row.avatar_key,
            background_key=row.background_key,
            restock_reminders_enabled=row.restock_reminders_enabled,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
