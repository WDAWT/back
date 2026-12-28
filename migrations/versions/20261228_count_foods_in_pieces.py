"""count foods in pieces

What a piece of the foods of the catalogue weighs comes from the USDA.
migrations/data/README.md says where to find it.

Revision: 7a0c52e9d1b6
Previous: b3f60d2e8a47
"""

import csv
from decimal import Decimal
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "7a0c52e9d1b6"
down_revision: str | None = "b3f60d2e8a47"
branch_labels: str | None = None
depends_on: str | None = None

WEIGHTS = Path(__file__).parent.parent / "data" / "piece-weights.csv"

# The previous version still answers. It reads `meal_foods` before `foods`, and writes them the
# other way round: whatever the order here, a request could hold one and wait for the other. After
# half a second, this gives everything back and tries again, before PostgreSQL sees a deadlock (one
# second) and fails the request.
LOCK = """
DO $$
BEGIN
    SET LOCAL lock_timeout = '500ms';
    LOOP
        BEGIN
            LOCK TABLE foods, meal_foods IN ACCESS EXCLUSIVE MODE;
            EXIT;
        EXCEPTION WHEN lock_not_available THEN
            PERFORM pg_sleep(0.1);
        END;
    END LOOP;
    SET LOCAL lock_timeout TO DEFAULT;
END $$
"""


def upgrade() -> None:
    op.execute(LOCK)
    op.add_column("foods", sa.Column("piece_weight", sa.Numeric(10, 3), nullable=True))
    op.create_check_constraint(op.f("ck_foods_piece_weight_positive"), "foods", "piece_weight > 0")
    op.add_column("meal_foods", sa.Column("pieces", sa.Numeric(10, 3), nullable=True))
    op.create_check_constraint(op.f("ck_meal_foods_pieces_positive"), "meal_foods", "pieces > 0")

    foods = sa.table(
        "foods",
        sa.column("ciqual_code", sa.String()),
        sa.column("piece_weight", sa.Numeric(10, 3)),
    )
    with WEIGHTS.open(encoding="utf-8", newline="") as file:
        weights = [
            {"code": row["ciqual_code"], "weight": Decimal(row["piece_weight"])}
            for row in csv.DictReader(file)
        ]
    op.get_bind().execute(
        sa.update(foods)
        .where(foods.c.ciqual_code == sa.bindparam("code"))
        .values(piece_weight=sa.bindparam("weight")),
        weights,
    )


def downgrade() -> None:
    op.execute(LOCK)
    # The meals keep their quantities: only the number of pieces is lost.
    op.drop_column("meal_foods", "pieces")
    op.drop_column("foods", "piece_weight")
