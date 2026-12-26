"""add workouts

Revision: 8c2d9f41a6e0
Previous: 5b7e20c4d1f8
"""

import sqlalchemy as sa
from alembic import op

revision: str = "8c2d9f41a6e0"
down_revision: str | None = "5b7e20c4d1f8"
branch_labels: str | None = None
depends_on: str | None = None

MOMENT = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "workouts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("updated_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workouts")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_workouts_owner_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_workouts_name_not_empty")),
    )
    op.create_index(op.f("ix_workouts_owner_id"), "workouts", ["owner_id"])

    op.create_table(
        "workout_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workout_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("rounds", sa.SmallInteger(), nullable=True),
        sa.Column("rest_seconds", sa.SmallInteger(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_tasks")),
        sa.ForeignKeyConstraint(
            ["workout_id"],
            ["workouts.id"],
            name=op.f("fk_workout_tasks_workout_id_workouts"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "workout_id", "position", name=op.f("uq_workout_tasks_workout_id_position")
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_workout_tasks_position_positive")),
        sa.CheckConstraint(
            "method IN ('classic', 'top_set', 'drop_set', 'bi_set', 'superset', 'circuit')",
            name=op.f("ck_workout_tasks_method"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(rounds, rest_seconds)"
            " = CASE WHEN method IN ('bi_set', 'superset', 'circuit') THEN 2 ELSE 0 END",
            name=op.f("ck_workout_tasks_rounds_of_a_group"),
        ),
        sa.CheckConstraint("rounds BETWEEN 1 AND 50", name=op.f("ck_workout_tasks_rounds")),
        sa.CheckConstraint(
            "rest_seconds BETWEEN 0 AND 3600", name=op.f("ck_workout_tasks_rest_seconds")
        ),
    )

    op.create_table(
        "workout_exercises",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_exercises")),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["workout_tasks.id"],
            name=op.f("fk_workout_exercises_task_id_workout_tasks"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "task_id", "position", name=op.f("uq_workout_exercises_task_id_position")
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_workout_exercises_position_positive")),
        sa.CheckConstraint("name <> ''", name=op.f("ck_workout_exercises_name_not_empty")),
    )

    op.create_table(
        "workout_sets",
        sa.Column("exercise_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("weight_kg", sa.Numeric(10, 3), nullable=True),
        sa.Column("reps", sa.SmallInteger(), nullable=False),
        sa.Column("rest_seconds", sa.SmallInteger(), nullable=True),
        sa.PrimaryKeyConstraint("exercise_id", "position", name=op.f("pk_workout_sets")),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["workout_exercises.id"],
            name=op.f("fk_workout_sets_exercise_id_workout_exercises"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_workout_sets_position_positive")),
        sa.CheckConstraint("weight_kg > 0", name=op.f("ck_workout_sets_weight_positive")),
        sa.CheckConstraint("reps BETWEEN 1 AND 1000", name=op.f("ck_workout_sets_reps")),
        sa.CheckConstraint(
            "rest_seconds BETWEEN 0 AND 3600", name=op.f("ck_workout_sets_rest_seconds")
        ),
    )

    # The previous version still creates days during a deployment, without this column.
    op.add_column(
        "diet_days", sa.Column("kind", sa.String(20), server_default="diet", nullable=False)
    )
    op.add_column("diet_days", sa.Column("workout_id", sa.Uuid(), nullable=True))
    op.add_column("diet_days", sa.Column("workout_time", sa.Time(), nullable=True))
    op.create_foreign_key(
        op.f("fk_diet_days_workout_id_workouts"),
        "diet_days",
        "workouts",
        ["workout_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_diet_days_workout_id"), "diet_days", ["workout_id"])
    op.create_check_constraint(
        op.f("ck_diet_days_kind"), "diet_days", "kind IN ('diet', 'diet_and_training', 'training')"
    )
    op.create_check_constraint(
        op.f("ck_diet_days_workout_of_a_training_day"),
        "diet_days",
        "(kind = 'diet') = (workout_time IS NULL) AND (kind <> 'diet' OR workout_id IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_diet_days_workout_of_a_training_day"), "diet_days")
    op.drop_constraint(op.f("ck_diet_days_kind"), "diet_days")
    op.drop_column("diet_days", "workout_time")
    op.drop_column("diet_days", "workout_id")
    op.drop_column("diet_days", "kind")
    op.drop_table("workout_sets")
    op.drop_table("workout_exercises")
    op.drop_table("workout_tasks")
    op.drop_table("workouts")
