from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.sqlalchemy.models import RefreshTokenRow
from src.domain.model.token import RefreshToken
from src.domain.ports.refresh_token_repository import RefreshTokenRepository


class SqlAlchemyRefreshTokenRepository(RefreshTokenRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, token: RefreshToken) -> None:
        self._session.add(
            RefreshTokenRow(
                id=token.id,
                user_id=token.user_id,
                token_hash=token.token_hash,
                created_at=token.created_at,
                expires_at=token.expires_at,
            )
        )

    async def find_user(self, token_hash: str, now: datetime) -> UUID | None:
        return await self._session.scalar(
            select(RefreshTokenRow.user_id).where(
                RefreshTokenRow.token_hash == token_hash,
                RefreshTokenRow.revoked_at.is_(None),
                RefreshTokenRow.expires_at > now,
            )
        )

    async def revoke(self, token_hash: str, now: datetime) -> bool:
        # Checks and writes in one statement. A second request waits for the first one to commit,
        # then sees that the token is revoked.
        revoked = await self._session.scalar(
            update(RefreshTokenRow)
            .where(
                RefreshTokenRow.token_hash == token_hash,
                RefreshTokenRow.revoked_at.is_(None),
                RefreshTokenRow.expires_at > now,
            )
            .values(revoked_at=now)
            .returning(RefreshTokenRow.id)
        )
        return revoked is not None

    async def revoke_all(self, user_id: UUID, now: datetime) -> None:
        await self._session.execute(
            update(RefreshTokenRow)
            .where(RefreshTokenRow.user_id == user_id, RefreshTokenRow.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    async def delete_expired(self, user_id: UUID, now: datetime) -> None:
        await self._session.execute(
            delete(RefreshTokenRow).where(
                RefreshTokenRow.user_id == user_id, RefreshTokenRow.expires_at <= now
            )
        )
