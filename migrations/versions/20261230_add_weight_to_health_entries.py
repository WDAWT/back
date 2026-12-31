"""add the weight to the health entries

Revision: 6a3f08d5e9b1
Previous: 1d9e4b7c2a50
"""

import sqlalchemy as sa
from alembic import op

revision: str = "6a3f08d5e9b1"
down_revision: str | None = "1d9e4b7c2a50"
branch_labels: str | None = None
depends_on: str | None = None

NOT_EMPTY = "ck_health_entries_not_empty"
ONLY_A_WEIGHT = """
DELETE FROM health_entries
WHERE num_nonnulls(sleep_minutes, sleep_quality, digestion_quality, stress_level, pain_level,
    fatigue_level, has_soreness, notes) = 0
"""


def upgrade() -> None:
    op.add_column("health_entries", sa.Column("weight_kg", sa.Numeric(10, 3), nullable=True))
    op.create_check_constraint(
        op.f("ck_health_entries_weight_kg"), "health_entries", "weight_kg > 0 AND weight_kg <= 500"
    )
    # The weight alone is enough.
    op.drop_constraint(op.f(NOT_EMPTY), "health_entries")
    op.create_check_constraint(
        op.f(NOT_EMPTY),
        "health_entries",
        "num_nonnulls(weight_kg, sleep_minutes, sleep_quality, digestion_quality, stress_level,"
        " pain_level, fatigue_level, has_soreness, notes) >= 1",
    )


def downgrade() -> None:
    # Without their weight, some entries say nothing any more, and the former rule refuses them.
    op.execute(ONLY_A_WEIGHT)
    op.drop_constraint(op.f(NOT_EMPTY), "health_entries")
    op.drop_column("health_entries", "weight_kg")
    op.create_check_constraint(
        op.f(NOT_EMPTY),
        "health_entries",
        "num_nonnulls(sleep_minutes, sleep_quality, digestion_quality, stress_level, pain_level,"
        " fatigue_level, has_soreness, notes) >= 1",
    )
