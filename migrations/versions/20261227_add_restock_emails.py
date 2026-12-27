"""add restock emails

Revision: 4e1a7d93b5c2
Previous: 8c2d9f41a6e0
"""

import sqlalchemy as sa
from alembic import op

revision: str = "4e1a7d93b5c2"
down_revision: str | None = "8c2d9f41a6e0"
branch_labels: str | None = None
depends_on: str | None = None

MOMENT = sa.DateTime(timezone=True)


def upgrade() -> None:
    # With their defaults, the previous version can still create accounts during the deployment.
    op.add_column(
        "users",
        sa.Column(
            "restock_emails_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "users",
        sa.Column("restock_email_days", sa.SmallInteger(), nullable=False, server_default="30"),
    )
    op.add_column("users", sa.Column("language", sa.String(2), nullable=False, server_default="fr"))
    op.create_check_constraint(
        op.f("ck_users_restock_email_days"), "users", "restock_email_days BETWEEN 8 AND 365"
    )
    op.create_check_constraint(op.f("ck_users_language"), "users", "language IN ('fr', 'en')")
    op.create_check_constraint(
        op.f("ck_users_restock_emails_verified"),
        "users",
        "NOT restock_emails_enabled OR email_verified_at IS NOT NULL",
    )

    op.add_column("supplements", sa.Column("restock_emailed_at", MOMENT, nullable=True))

    op.create_table(
        "restock_calendars",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column("read_at", MOMENT, nullable=True),
        sa.Column("file_date", sa.Date(), nullable=True),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_restock_calendars")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_restock_calendars_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("token", name=op.f("uq_restock_calendars_token")),
        sa.CheckConstraint(
            "char_length(token) >= 32", name=op.f("ck_restock_calendars_token_length")
        ),
    )


def downgrade() -> None:
    op.drop_table("restock_calendars")
    op.drop_column("supplements", "restock_emailed_at")
    # The constraints on these columns go with them.
    op.drop_column("users", "restock_emails_enabled")
    op.drop_column("users", "restock_email_days")
    op.drop_column("users", "language")
