"""add exercises, workout logs and charts

Revision: b3f60d2e8a47
Previous: 4e1a7d93b5c2
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b3f60d2e8a47"
down_revision: str | None = "4e1a7d93b5c2"
branch_labels: str | None = None
depends_on: str | None = None

MOMENT = sa.DateTime(timezone=True)
METHODS = "method IN ('classic', 'top_set', 'drop_set', 'bi_set', 'superset', 'circuit')"

# One exercise for each name of each member, whatever its case, written as it was the first time.
FROM_THE_NAMES = """
INSERT INTO exercises (id, owner_id, name, muscle, hidden, created_at, updated_at)
SELECT gen_random_uuid(), owner_id, name, NULL, false, created_at, created_at
FROM (
    SELECT DISTINCT ON (workouts.owner_id, lower(planned.name))
        workouts.owner_id, planned.name, workouts.created_at
    FROM workout_exercises AS planned
    JOIN workout_tasks ON workout_tasks.id = planned.task_id
    JOIN workouts ON workouts.id = workout_tasks.workout_id
    ORDER BY workouts.owner_id, lower(planned.name),
        workouts.created_at, workouts.id, workout_tasks.position, planned.position
) AS first_time
"""
LINK = """
UPDATE workout_exercises AS planned
SET exercise_id = exercises.id
FROM workout_tasks, workouts, exercises
WHERE workout_tasks.id = planned.task_id
    AND workouts.id = workout_tasks.workout_id
    AND exercises.owner_id = workouts.owner_id
    AND lower(exercises.name) = lower(planned.name)
"""


def upgrade() -> None:
    op.create_table(
        "exercises",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("muscle", sa.String(20), nullable=True),
        sa.Column("hidden", sa.Boolean(), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("updated_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exercises")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_exercises_owner_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint("name <> ''", name=op.f("ck_exercises_name_not_empty")),
        sa.CheckConstraint(
            "muscle IN ('chest', 'back', 'shoulders', 'traps', 'biceps', 'triceps', 'forearms',"
            " 'abs', 'quads', 'hamstrings', 'glutes', 'calves', 'other')",
            name=op.f("ck_exercises_muscle"),
        ),
    )
    op.create_index(
        op.f("uq_exercises_owner_id_name"),
        "exercises",
        ["owner_id", sa.text("lower(name)")],
        unique=True,
    )

    # The previous version still answers, and always reads `workouts` before the two others. Those
    # of its requests that have started end first, and the next ones wait: none blocks the migration
    # halfway.
    op.execute("LOCK TABLE workouts IN ACCESS EXCLUSIVE MODE")
    op.execute("LOCK TABLE workout_exercises, workout_sets IN ACCESS EXCLUSIVE MODE")

    # `name` stays for the previous version, which reads it until it is replaced. The next version
    # removes it.
    op.add_column("workout_exercises", sa.Column("exercise_id", sa.Uuid(), nullable=True))
    op.execute(FROM_THE_NAMES)
    op.execute(LINK)
    op.alter_column("workout_exercises", "exercise_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_workout_exercises_exercise_id_exercises"),
        "workout_exercises",
        "exercises",
        ["exercise_id"],
        ["id"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_index(op.f("ix_workout_exercises_exercise_id"), "workout_exercises", ["exercise_id"])

    op.add_column("workout_sets", sa.Column("reps_max", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        op.f("ck_workout_sets_reps_max"), "workout_sets", "reps_max > reps AND reps_max <= 1000"
    )

    op.create_table(
        "workout_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("workout_id", sa.Uuid(), nullable=True),
        sa.Column("workout_name", sa.String(100), nullable=False),
        sa.Column("done_on", sa.Date(), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("updated_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_logs")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_workout_logs_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workout_id"],
            ["workouts.id"],
            name=op.f("fk_workout_logs_workout_id_workouts"),
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "workout_name <> ''", name=op.f("ck_workout_logs_workout_name_not_empty")
        ),
    )
    op.create_index(
        op.f("ix_workout_logs_owner_id_done_on"), "workout_logs", ["owner_id", "done_on"]
    )
    op.create_index(op.f("ix_workout_logs_workout_id"), "workout_logs", ["workout_id"])

    op.create_table(
        "workout_log_exercises",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("log_id", sa.Uuid(), nullable=False),
        sa.Column("exercise_id", sa.Uuid(), nullable=False),
        sa.Column("task_position", sa.SmallInteger(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workout_log_exercises")),
        sa.ForeignKeyConstraint(
            ["log_id"],
            ["workout_logs.id"],
            name=op.f("fk_workout_log_exercises_log_id_workout_logs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name=op.f("fk_workout_log_exercises_exercise_id_exercises"),
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.UniqueConstraint(
            "log_id",
            "task_position",
            "position",
            name=op.f("uq_workout_log_exercises_log_id_task_position_position"),
        ),
        sa.CheckConstraint(
            "task_position >= 1 AND position >= 1",
            name=op.f("ck_workout_log_exercises_positions_positive"),
        ),
        sa.CheckConstraint(METHODS, name=op.f("ck_workout_log_exercises_method")),
    )
    op.create_index(
        op.f("ix_workout_log_exercises_exercise_id"), "workout_log_exercises", ["exercise_id"]
    )

    op.create_table(
        "workout_log_sets",
        sa.Column("log_exercise_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("weight_kg", sa.Numeric(10, 3), nullable=True),
        sa.Column("reps", sa.SmallInteger(), nullable=False),
        sa.PrimaryKeyConstraint("log_exercise_id", "position", name=op.f("pk_workout_log_sets")),
        sa.ForeignKeyConstraint(
            ["log_exercise_id"],
            ["workout_log_exercises.id"],
            name=op.f("fk_workout_log_sets_log_exercise_id_workout_log_exercises"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_workout_log_sets_position_positive")),
        sa.CheckConstraint("weight_kg > 0", name=op.f("ck_workout_log_sets_weight_positive")),
        sa.CheckConstraint("reps BETWEEN 1 AND 1000", name=op.f("ck_workout_log_sets_reps")),
    )

    op.create_table(
        "charts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(100), nullable=True),
        sa.Column("settings", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("updated_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_charts")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_charts_owner_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_charts_position_positive")),
        sa.CheckConstraint("name <> ''", name=op.f("ck_charts_name_not_empty")),
    )
    op.create_index(op.f("ix_charts_owner_id"), "charts", ["owner_id"])

    op.create_table(
        "chart_exercises",
        sa.Column("chart_id", sa.Uuid(), nullable=False),
        sa.Column("exercise_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.PrimaryKeyConstraint("chart_id", "exercise_id", name=op.f("pk_chart_exercises")),
        sa.ForeignKeyConstraint(
            ["chart_id"],
            ["charts.id"],
            name=op.f("fk_chart_exercises_chart_id_charts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name=op.f("fk_chart_exercises_exercise_id_exercises"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("position >= 1", name=op.f("ck_chart_exercises_position_positive")),
    )
    op.create_index(op.f("ix_chart_exercises_exercise_id"), "chart_exercises", ["exercise_id"])


def downgrade() -> None:
    op.drop_table("chart_exercises")
    op.drop_table("charts")
    op.drop_table("workout_log_sets")
    op.drop_table("workout_log_exercises")
    op.drop_table("workout_logs")
    op.drop_column("workout_sets", "reps_max")
    # An exercise renamed since then has its new name in `exercises` only.
    op.execute(
        "UPDATE workout_exercises AS planned SET name = exercises.name"
        " FROM exercises WHERE exercises.id = planned.exercise_id"
    )
    op.drop_column("workout_exercises", "exercise_id")
    op.drop_table("exercises")
