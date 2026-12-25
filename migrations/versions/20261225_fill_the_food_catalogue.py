"""fill the food catalogue

The foods of the Ciqual table 2025 (Anses) that have their four main values.
migrations/data/README.md says where they come from.

Revision: 81c1f0a62d3e
Previous: 5e7eb079283d
"""

import csv
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "81c1f0a62d3e"
down_revision: str | None = "5e7eb079283d"
branch_labels: str | None = None
depends_on: str | None = None

CATALOGUE = Path(__file__).parent.parent / "data" / "ciqual-2025.csv"
TEXTS = ("ciqual_code", "name", "name_en", "search_text")
NUTRIENTS = ("energy_kcal", "carbs", "protein", "fiber", "fat")


def upgrade() -> None:
    now = datetime.now(UTC)
    # Described here rather than imported from the models, which will change with later versions.
    foods = sa.table(
        "foods",
        sa.column("id", sa.Uuid()),
        *(sa.column(name, sa.String()) for name in (*TEXTS, "unit")),
        *(sa.column(name, sa.Numeric(10, 3)) for name in NUTRIENTS),
        *(sa.column(name, sa.DateTime(timezone=True)) for name in ("created_at", "updated_at")),
    )
    with CATALOGUE.open(encoding="utf-8", newline="") as file:
        rows = [
            {
                "id": uuid4(),
                "unit": "gram",
                "created_at": now,
                "updated_at": now,
                **{name: row[name] for name in TEXTS},
                # Only the fibre can be unknown.
                **{name: Decimal(row[name]) if row[name] else None for name in NUTRIENTS},
            }
            for row in csv.DictReader(file)
        ]
    op.bulk_insert(foods, rows)


def downgrade() -> None:
    op.execute("DELETE FROM foods WHERE ciqual_code IS NOT NULL")
