from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.sqlalchemy.models import EmailLinkRow
from src.domain.model.email_link import EmailLink, LinkPurpose
from src.domain.ports.email_link_repository import EmailLinkRepository


class SqlAlchemyEmailLinkRepository(EmailLinkRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, link: EmailLink) -> None:
        self._session.add(
            EmailLinkRow(
                id=link.id,
                user_id=link.user_id,
                purpose=link.purpose,
                token_hash=link.token_hash,
                created_at=link.created_at,
                expires_at=link.expires_at,
            )
        )

    async def find_user(self, token_hash: str, purpose: LinkPurpose, now: datetime) -> UUID | None:
        return await self._session.scalar(
            select(EmailLinkRow.user_id).where(
                EmailLinkRow.token_hash == token_hash,
                EmailLinkRow.purpose == purpose,
                EmailLinkRow.revoked_at.is_(None),
                EmailLinkRow.expires_at > now,
            )
        )

    async def revoke(self, token_hash: str, now: datetime) -> bool:
        # Checks and writes in one statement, so the same link is never accepted twice.
        revoked = await self._session.scalar(
            update(EmailLinkRow)
            .where(
                EmailLinkRow.token_hash == token_hash,
                EmailLinkRow.revoked_at.is_(None),
                EmailLinkRow.expires_at > now,
            )
            .values(revoked_at=now)
            .returning(EmailLinkRow.id)
        )
        return revoked is not None

    async def revoke_all(
        self, user_id: UUID, purposes: Collection[LinkPurpose], now: datetime
    ) -> None:
        await self._session.execute(
            update(EmailLinkRow)
            .where(
                EmailLinkRow.user_id == user_id,
                EmailLinkRow.purpose.in_(purposes),
                EmailLinkRow.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    async def count_since(self, user_id: UUID, moment: datetime) -> int:
        count = await self._session.scalar(
            select(func.count())
            .select_from(EmailLinkRow)
            .where(EmailLinkRow.user_id == user_id, EmailLinkRow.created_at > moment)
        )
        return count or 0

    async def delete_until(self, user_id: UUID, moment: datetime) -> None:
        await self._session.execute(
            delete(EmailLinkRow).where(
                EmailLinkRow.user_id == user_id, EmailLinkRow.created_at <= moment
            )
        )
