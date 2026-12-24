"""The tables described in docs/database.md.

Only Alembic creates or changes them. After editing this file, generate a migration.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        }
    )
    type_annotation_map: ClassVar = {
        datetime: DateTime(timezone=True),
        Decimal: Numeric(10, 3),
        int: SmallInteger,
    }


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    username: Mapped[str] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255))
    roles: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    avatar_key: Mapped[str | None] = mapped_column(String(255))
    background_key: Mapped[str | None] = mapped_column(String(255))
    restock_reminders_enabled: Mapped[bool]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("char_length(username) >= 3", name="username_length"),
        CheckConstraint(
            "cardinality(roles) >= 1 AND roles <@ ARRAY['user', 'admin']::varchar[]", name="roles"
        ),
        # "Alice" and "alice" are the same username.
        Index("uq_users_username", func.lower(username), unique=True),
    )


class RefreshTokenRow(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime]


class SupplementRow(Base):
    __tablename__ = "supplements"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(2000))
    image_key: Mapped[str | None] = mapped_column(String(255))
    purchase_url: Mapped[str | None] = mapped_column(String(2048))
    affiliate_code: Mapped[str | None] = mapped_column(String(100))
    strength: Mapped[str | None] = mapped_column(String(100))
    dose_unit: Mapped[str] = mapped_column(String(20))
    timing: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    # From the oldest to the current one, always read and written with the supplement.
    doses: Mapped[list[DoseRow]] = relationship(
        order_by="DoseRow.starts_on",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("purchase_url ~ '^https?://'", name="purchase_url_http"),
        CheckConstraint(
            "dose_unit IN ('capsule', 'tablet', 'gram', 'milliliter', 'scoop', 'drop', 'sachet')",
            name="dose_unit",
        ),
    )


class DoseRow(Base):
    __tablename__ = "doses"

    supplement_id: Mapped[UUID] = mapped_column(
        ForeignKey("supplements.id", ondelete="CASCADE"), primary_key=True
    )
    starts_on: Mapped[date] = mapped_column(primary_key=True)
    dose_amount: Mapped[Decimal]
    intakes_per_day: Mapped[int]
    days_per_week: Mapped[int]

    __table_args__ = (
        CheckConstraint("dose_amount > 0", name="dose_amount_positive"),
        CheckConstraint("intakes_per_day >= 1", name="intakes_per_day_positive"),
        CheckConstraint("days_per_week BETWEEN 1 AND 7", name="days_per_week_range"),
    )


class RestockRow(Base):
    __tablename__ = "restocks"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    supplement_id: Mapped[UUID] = mapped_column(
        ForeignKey("supplements.id", ondelete="CASCADE"), index=True
    )
    purchased_on: Mapped[date]
    quantity: Mapped[Decimal]
    reminded_at: Mapped[datetime | None]
    created_at: Mapped[datetime]

    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)


class NotificationRow(Base):
    __tablename__ = "notifications"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    supplement_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("supplements.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime]
    read_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint("title <> ''", name="title_not_empty"),
        CheckConstraint("description <> ''", name="description_not_empty"),
        # Serves the notifications of a user, from newest to oldest.
        Index(None, "user_id", "created_at"),
    )
