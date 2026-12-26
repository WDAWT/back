"""add health entries

Revision: 5b7e20c4d1f8
Previous: 3f0a1c7be942
"""

import sqlalchemy as sa
from alembic import op

revision: str = "5b7e20c4d1f8"
down_revision: str | None = "3f0a1c7be942"
branch_labels: str | None = None
depends_on: str | None = None

MOMENT = sa.DateTime(timezone=True)
SCORES = ("sleep_quality", "digestion_quality", "stress_level", "pain_level", "fatigue_level")


def upgrade() -> None:
    # The previous version still creates accounts during a deployment, without these columns.
    op.add_column(
        "users",
        sa.Column("health_frequency", sa.String(20), server_default="daily", nullable=False),
    )
    op.add_column(
        "users", sa.Column("health_shared", sa.Boolean(), server_default=sa.true(), nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_users_health_frequency"), "users", "health_frequency IN ('daily', 'weekly')"
    )

    op.create_table(
        "health_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("period", sa.String(20), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("sleep_minutes", sa.SmallInteger(), nullable=True),
        *(sa.Column(name, sa.SmallInteger(), nullable=True) for name in SCORES),
        sa.Column("has_soreness", sa.Boolean(), nullable=True),
        sa.Column("soreness_areas", sa.String(500), nullable=True),
        sa.Column("notes", sa.String(2000), nullable=True),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("updated_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_health_entries")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_health_entries_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "owner_id",
            "starts_on",
            "period",
            name=op.f("uq_health_entries_owner_id_starts_on_period"),
        ),
        sa.CheckConstraint("period IN ('day', 'week')", name=op.f("ck_health_entries_period")),
        sa.CheckConstraint(
            "period = 'day' OR EXTRACT(isodow FROM starts_on) = 1",
            name=op.f("ck_health_entries_week_starts_on_monday"),
        ),
        sa.CheckConstraint(
            "sleep_minutes BETWEEN 0 AND 1440", name=op.f("ck_health_entries_sleep_minutes")
        ),
        sa.CheckConstraint(
            f"least({', '.join(SCORES)}) >= 0 AND greatest({', '.join(SCORES)}) <= 10",
            name=op.f("ck_health_entries_scores"),
        ),
        sa.CheckConstraint(
            "soreness_areas IS NULL OR has_soreness IS TRUE",
            name=op.f("ck_health_entries_soreness_areas"),
        ),
        sa.CheckConstraint(
            "soreness_areas <> '' AND notes <> ''", name=op.f("ck_health_entries_texts_not_empty")
        ),
        sa.CheckConstraint(
            f"num_nonnulls(sleep_minutes, {', '.join(SCORES)}, has_soreness, notes) >= 1",
            name=op.f("ck_health_entries_not_empty"),
        ),
    )


def downgrade() -> None:
    op.drop_table("health_entries")
    op.drop_constraint(op.f("ck_users_health_frequency"), "users")
    op.drop_column("users", "health_shared")
    op.drop_column("users", "health_frequency")
