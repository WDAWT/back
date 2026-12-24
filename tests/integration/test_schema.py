"""The rules of docs/database.md hold in PostgreSQL, whatever the code above it does."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.sqlalchemy.models import (
    Base,
    DoseRow,
    NotificationRow,
    RefreshTokenRow,
    RestockRow,
    SupplementRow,
    UserRow,
)
from src.container import Container

NOW = datetime(2027, 1, 1, tzinfo=UTC)
ALICE = UUID(int=1)
MAGNESIUM = UUID(int=2)


def user(**changes: object) -> UserRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "email": "bob@example.com",
        "username": "Bob",
        "password_hash": "hash",
        "roles": ["user"],
        "restock_reminders_enabled": False,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return UserRow(**values | changes)


def token(**changes: object) -> RefreshTokenRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "user_id": ALICE,
        "token_hash": uuid4().hex,
        "expires_at": NOW,
        "created_at": NOW,
    }
    return RefreshTokenRow(**values | changes)


def supplement(**changes: object) -> SupplementRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "name": "Creatine",
        "dose_unit": "gram",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return SupplementRow(**values | changes)


def dose(**changes: object) -> DoseRow:
    values: dict[str, object] = {
        "supplement_id": MAGNESIUM,
        "starts_on": date(2027, 1, 8),
        "dose_amount": Decimal("0.001"),
        "intakes_per_day": 1,
        "days_per_week": 7,
    }
    return DoseRow(**values | changes)


def restock(**changes: object) -> RestockRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "supplement_id": MAGNESIUM,
        "purchased_on": date(2027, 1, 1),
        "quantity": Decimal(120),
        "created_at": NOW,
    }
    return RestockRow(**values | changes)


def notification(**changes: object) -> NotificationRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "user_id": ALICE,
        "title": "Magnésium",
        "description": "Bientôt à court",
        "created_at": NOW,
    }
    return NotificationRow(**values | changes)


@pytest.fixture
async def session(container: Container) -> AsyncIterator[AsyncSession]:
    """Contains Alice and her magnesium. Nothing is committed."""
    async with AsyncSession(container.database.engine) as session:
        for row in (
            user(id=ALICE, email="alice@example.com", username="Alice"),
            supplement(id=MAGNESIUM, name="Magnesium", dose_unit="capsule"),
            dose(starts_on=date(2027, 1, 1)),
        ):
            session.add(row)
            await session.flush()
        session.expunge_all()
        yield session


@pytest.mark.parametrize(
    "row",
    [
        user(roles=["user", "admin"]),
        token(),
        supplement(purchase_url="https://shop.example/creatine"),
        dose(),
        dose(days_per_week=1),
        restock(quantity=Decimal("0.001")),
        notification(),
        notification(supplement_id=MAGNESIUM),
    ],
)
async def test_accepts_a_valid_row(session: AsyncSession, row: Base) -> None:
    session.add(row)
    await session.flush()


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (user(email="alice@example.com"), "uq_users_email"),
        (user(email="Bob@example.com"), "ck_users_email_lowercase"),
        (user(username="ALICE"), "uq_users_username"),
        (user(username="Bo"), "ck_users_username_length"),
        (user(roles=[]), "ck_users_roles"),
        (user(roles=["user", "root"]), "ck_users_roles"),
        (token(user_id=uuid4()), "fk_refresh_tokens_user_id_users"),
        (supplement(name=""), "ck_supplements_name_not_empty"),
        (supplement(dose_unit="pill"), "ck_supplements_dose_unit"),
        (supplement(purchase_url="javascript:alert(1)"), "ck_supplements_purchase_url_http"),
        (dose(starts_on=date(2027, 1, 1)), "pk_doses"),
        (dose(dose_amount=Decimal(0)), "ck_doses_dose_amount_positive"),
        (dose(intakes_per_day=0), "ck_doses_intakes_per_day_positive"),
        (dose(days_per_week=0), "ck_doses_days_per_week_range"),
        (dose(days_per_week=8), "ck_doses_days_per_week_range"),
        (restock(quantity=Decimal(0)), "ck_restocks_quantity_positive"),
        (notification(title=""), "ck_notifications_title_not_empty"),
        (notification(description=""), "ck_notifications_description_not_empty"),
    ],
)
async def test_refuses_an_invalid_row(session: AsyncSession, row: Base, constraint: str) -> None:
    session.add(row)

    with pytest.raises(IntegrityError, match=f'"{constraint}"'):
        await session.flush()


async def test_a_token_is_unique(session: AsyncSession) -> None:
    session.add_all([token(token_hash="same"), token(token_hash="same")])

    with pytest.raises(IntegrityError, match="uq_refresh_tokens_token_hash"):
        await session.flush()


async def test_deleting_deletes_everything_that_depends_on_it(session: AsyncSession) -> None:
    async def count() -> dict[str, int]:
        return {
            name: await session.scalar(select(func.count()).select_from(table)) or 0
            for name, table in Base.metadata.tables.items()
        }

    session.add_all([token(), restock(), notification(supplement_id=MAGNESIUM), notification()])
    await session.flush()

    await session.delete(await session.get_one(SupplementRow, MAGNESIUM))
    await session.flush()
    assert await count() == {
        "users": 1,
        "refresh_tokens": 1,
        "supplements": 0,
        "doses": 0,
        "restocks": 0,
        "notifications": 1,
    }

    await session.delete(await session.get_one(UserRow, ALICE))
    await session.flush()
    assert set((await count()).values()) == {0}
