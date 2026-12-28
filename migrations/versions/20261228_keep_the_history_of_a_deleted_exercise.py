"""keep the history of a deleted exercise

One that left the list keeps its name. Only those in the list must have different names, so that a
new one with another muscle does not take its history.

Revision: c4e81b6f03da
Previous: 7a0c52e9d1b6
"""

import sqlalchemy as sa
from alembic import op

revision: str = "c4e81b6f03da"
down_revision: str | None = "7a0c52e9d1b6"
branch_labels: str | None = None
depends_on: str | None = None

NAME = "uq_exercises_owner_id_name"


def upgrade() -> None:
    op.drop_index(NAME, table_name="exercises")
    op.create_index(
        NAME,
        "exercises",
        ["owner_id", sa.literal_column("lower(name)")],
        unique=True,
        postgresql_where=sa.text("NOT hidden"),
    )
    op.create_index(op.f("ix_exercises_owner_id"), "exercises", ["owner_id"])


def downgrade() -> None:
    # The former index refuses two exercises with the same name. Nothing is merged: the one in the
    # list keeps its name, or else the last that left it, and the others get the end of their
    # identifier, such as "Pull-up (8f0c9a52b1d3)".
    op.execute(
        """
        UPDATE exercises SET name = left(name, 85) || ' (' || right(id::text, 12) || ')'
        FROM (
            SELECT id AS same_id, row_number() OVER (
                PARTITION BY owner_id, lower(name) ORDER BY hidden, updated_at DESC, id
            ) AS rank
            FROM exercises
        ) AS same
        WHERE same_id = id AND rank > 1
        """
    )
    op.drop_index(op.f("ix_exercises_owner_id"), table_name="exercises")
    op.drop_index(NAME, table_name="exercises")
    op.create_index(NAME, "exercises", ["owner_id", sa.literal_column("lower(name)")], unique=True)
