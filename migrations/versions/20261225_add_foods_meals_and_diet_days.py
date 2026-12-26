"""add foods, meals and diet days

The tables of v0.2, as described in docs/database.md. Nothing that exists changes, except five
optional columns on the supplements: the previous version keeps working on this schema.

Revision: 5e7eb079283d
Previous: db99139cc158
"""

import sqlalchemy as sa
from alembic import op

revision: str = "5e7eb079283d"
down_revision: str | None = "db99139cc158"
branch_labels: str | None = None
depends_on: str | None = None

NUTRIENTS = ("energy_kcal", "carbs", "protein", "fiber", "fat")


def upgrade() -> None:
    for nutrient in NUTRIENTS:
        op.add_column("supplements", sa.Column(nutrient, sa.Numeric(10, 3), nullable=True))
    op.create_check_constraint(
        op.f("ck_supplements_nutrition_complete"),
        "supplements",
        "num_nonnulls(energy_kcal, carbs, protein, fat) IN (0, 4)"
        " AND (fiber IS NULL OR energy_kcal IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f("ck_supplements_nutrition_positive"),
        "supplements",
        "least(energy_kcal, carbs, protein, fiber, fat) >= 0",
    )

    op.create_table(
        "foods",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("ciqual_code", sa.String(10), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_en", sa.String(200), nullable=True),
        sa.Column("search_text", sa.String(500), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("energy_kcal", sa.Numeric(10, 3), nullable=False),
        sa.Column("carbs", sa.Numeric(10, 3), nullable=False),
        sa.Column("protein", sa.Numeric(10, 3), nullable=False),
        sa.Column("fiber", sa.Numeric(10, 3), nullable=True),
        sa.Column("fat", sa.Numeric(10, 3), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_foods")),
        sa.UniqueConstraint("ciqual_code", name=op.f("uq_foods_ciqual_code")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_foods_owner_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_foods_name_not_empty")),
        sa.CheckConstraint("unit IN ('gram', 'milliliter')", name=op.f("ck_foods_unit")),
        sa.CheckConstraint(
            "num_nonnulls(owner_id, ciqual_code) = 1", name=op.f("ck_foods_owner_or_ciqual")
        ),
        sa.CheckConstraint(
            "energy_kcal BETWEEN 0 AND 900", name=op.f("ck_foods_energy_kcal_range")
        ),
        sa.CheckConstraint(
            "least(carbs, protein, fiber, fat) >= 0 "
            "AND greatest(carbs, protein, fiber, fat) <= 100",
            name=op.f("ck_foods_nutrients_range"),
        ),
    )
    op.create_index(op.f("ix_foods_owner_id"), "foods", ["owner_id"])

    op.create_table(
        "meals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meals")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_meals_owner_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_meals_name_not_empty")),
    )
    op.create_index(op.f("ix_meals_owner_id"), "meals", ["owner_id"])

    for table, part, parts in (
        ("meal_foods", "food_id", "foods"),
        ("meal_supplements", "supplement_id", "supplements"),
    ):
        op.create_table(
            table,
            sa.Column("meal_id", sa.Uuid(), nullable=False),
            sa.Column(part, sa.Uuid(), nullable=False),
            sa.Column("position", sa.SmallInteger(), nullable=False),
            sa.Column("quantity", sa.Numeric(10, 3), nullable=False),
            sa.PrimaryKeyConstraint("meal_id", part, name=op.f(f"pk_{table}")),
            sa.ForeignKeyConstraint(
                ["meal_id"],
                ["meals.id"],
                name=op.f(f"fk_{table}_meal_id_meals"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                [part], [f"{parts}.id"], name=op.f(f"fk_{table}_{part}_{parts}"), ondelete="CASCADE"
            ),
            sa.CheckConstraint("position >= 1", name=op.f(f"ck_{table}_position_positive")),
            sa.CheckConstraint("quantity > 0", name=op.f(f"ck_{table}_quantity_positive")),
        )
        op.create_index(op.f(f"ix_{table}_{part}"), table, [part])

    op.create_table(
        "diet_days",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_diet_days")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_diet_days_owner_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_diet_days_name_not_empty")),
        sa.CheckConstraint("position >= 1", name=op.f("ck_diet_days_position_positive")),
    )
    op.create_index(op.f("ix_diet_days_owner_id"), "diet_days", ["owner_id"])

    op.create_table(
        "diet_day_meals",
        sa.Column("diet_day_id", sa.Uuid(), nullable=False),
        sa.Column("meal_time", sa.Time(), nullable=False),
        sa.Column("meal_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint(
            "diet_day_id", "meal_time", "meal_id", name=op.f("pk_diet_day_meals")
        ),
        sa.ForeignKeyConstraint(
            ["diet_day_id"],
            ["diet_days.id"],
            name=op.f("fk_diet_day_meals_diet_day_id_diet_days"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["meal_id"],
            ["meals.id"],
            name=op.f("fk_diet_day_meals_meal_id_meals"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_diet_day_meals_meal_id"), "diet_day_meals", ["meal_id"])


def downgrade() -> None:
    op.drop_table("diet_day_meals")
    op.drop_table("diet_days")
    op.drop_table("meal_supplements")
    op.drop_table("meal_foods")
    op.drop_table("meals")
    op.drop_table("foods")
    op.drop_constraint(op.f("ck_supplements_nutrition_positive"), "supplements")
    op.drop_constraint(op.f("ck_supplements_nutrition_complete"), "supplements")
    for nutrient in reversed(NUTRIENTS):
        op.drop_column("supplements", nutrient)
