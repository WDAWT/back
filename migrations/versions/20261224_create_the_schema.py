"""create the schema

Every table of v0.1, as described in docs/database.md.

Revision: db99139cc158
Previous:
"""

import sqlalchemy as sa
from alembic import op

revision: str = "db99139cc158"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("username", sa.String(30), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("roles", sa.ARRAY(sa.String(20)), nullable=False),
        sa.Column("avatar_key", sa.String(255), nullable=True),
        sa.Column("background_key", sa.String(255), nullable=True),
        sa.Column("restock_reminders_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.CheckConstraint("char_length(username) >= 3", name=op.f("ck_users_username_length")),
        sa.CheckConstraint(
            "cardinality(roles) >= 1 AND roles <@ ARRAY['user', 'admin']::varchar[]",
            name=op.f("ck_users_roles"),
        ),
    )
    op.create_index("uq_users_username", "users", [sa.text("lower(username)")], unique=True)

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_refresh_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_refresh_tokens_user_id"), "refresh_tokens", ["user_id"])

    op.create_table(
        "supplements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("image_key", sa.String(255), nullable=True),
        sa.Column("purchase_url", sa.String(2048), nullable=True),
        sa.Column("affiliate_code", sa.String(100), nullable=True),
        sa.Column("strength", sa.String(100), nullable=True),
        sa.Column("dose_unit", sa.String(20), nullable=False),
        sa.Column("timing", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplements")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_supplements_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_supplements_name_not_empty")),
        sa.CheckConstraint(
            "purchase_url ~ '^https?://'", name=op.f("ck_supplements_purchase_url_http")
        ),
        sa.CheckConstraint(
            "dose_unit IN ('capsule', 'tablet', 'gram', 'milliliter', 'scoop', 'drop', 'sachet')",
            name=op.f("ck_supplements_dose_unit"),
        ),
    )
    op.create_index(op.f("ix_supplements_owner_id"), "supplements", ["owner_id"])

    op.create_table(
        "doses",
        sa.Column("supplement_id", sa.Uuid(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("dose_amount", sa.Numeric(10, 3), nullable=False),
        sa.Column("intakes_per_day", sa.SmallInteger(), nullable=False),
        sa.Column("days_per_week", sa.SmallInteger(), nullable=False),
        sa.PrimaryKeyConstraint("supplement_id", "starts_on", name=op.f("pk_doses")),
        sa.ForeignKeyConstraint(
            ["supplement_id"],
            ["supplements.id"],
            name=op.f("fk_doses_supplement_id_supplements"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("dose_amount > 0", name=op.f("ck_doses_dose_amount_positive")),
        sa.CheckConstraint("intakes_per_day >= 1", name=op.f("ck_doses_intakes_per_day_positive")),
        sa.CheckConstraint(
            "days_per_week BETWEEN 1 AND 7", name=op.f("ck_doses_days_per_week_range")
        ),
    )

    op.create_table(
        "restocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplement_id", sa.Uuid(), nullable=False),
        sa.Column("purchased_on", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Numeric(10, 3), nullable=False),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restocks")),
        sa.ForeignKeyConstraint(
            ["supplement_id"],
            ["supplements.id"],
            name=op.f("fk_restocks_supplement_id_supplements"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_restocks_quantity_positive")),
    )
    op.create_index(op.f("ix_restocks_supplement_id"), "restocks", ["supplement_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("supplement_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.String(1000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notifications_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supplement_id"],
            ["supplements.id"],
            name=op.f("fk_notifications_supplement_id_supplements"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("title <> ''", name=op.f("ck_notifications_title_not_empty")),
        sa.CheckConstraint(
            "description <> ''", name=op.f("ck_notifications_description_not_empty")
        ),
    )
    op.create_index(op.f("ix_notifications_supplement_id"), "notifications", ["supplement_id"])
    op.create_index(
        op.f("ix_notifications_user_id_created_at"), "notifications", ["user_id", "created_at"]
    )


def downgrade() -> None:
    # Dropping a table drops its indexes too.
    op.drop_table("notifications")
    op.drop_table("restocks")
    op.drop_table("doses")
    op.drop_table("supplements")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
