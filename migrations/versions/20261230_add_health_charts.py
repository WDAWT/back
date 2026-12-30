"""add health charts

Revision: 9c52b7e1f4d6
Previous: 6a3f08d5e9b1
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9c52b7e1f4d6"
down_revision: str | None = "6a3f08d5e9b1"
branch_labels: str | None = None
depends_on: str | None = None

MOMENT = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "health_charts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(100), nullable=True),
        sa.Column("settings", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("updated_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_health_charts")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_health_charts_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_health_charts_position_positive")),
        sa.CheckConstraint("name <> ''", name=op.f("ck_health_charts_name_not_empty")),
    )
    op.create_index(op.f("ix_health_charts_owner_id"), "health_charts", ["owner_id"])


def downgrade() -> None:
    op.drop_table("health_charts")
