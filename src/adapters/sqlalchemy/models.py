"""The tables described in docs/database.md.

Only Alembic creates or changes them. After editing this file, generate a migration.
"""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# For what a meal or a day is made of. Deleting a food, a supplement or a meal at the same moment
# can remove these rows first: there is then nothing left to delete, and nothing to warn about.
MAY_BE_GONE = {"confirm_deleted_rows": False}


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        }
    )
    type_annotation_map: ClassVar = {
        datetime: DateTime(timezone=True),
        Decimal: Numeric(10, 3),
        int: SmallInteger,
        time: Time(),
    }


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    username: Mapped[str] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255))
    roles: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    avatar_key: Mapped[str | None] = mapped_column(String(255))
    background_key: Mapped[str | None] = mapped_column(String(255))
    restock_reminders_enabled: Mapped[bool]
    # With the kind of a day, the only defaults of the schema: during a deployment, the previous
    # version still creates accounts without knowing these columns.
    health_frequency: Mapped[str] = mapped_column(String(20), server_default="daily")
    health_shared: Mapped[bool] = mapped_column(server_default=true())
    restock_emails_enabled: Mapped[bool] = mapped_column(server_default=false())
    restock_email_days: Mapped[int] = mapped_column(server_default="30")
    language: Mapped[str] = mapped_column(String(2), server_default="fr")
    # Empty until the owner opens the link sent to the address.
    email_verified_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("char_length(username) >= 3", name="username_length"),
        CheckConstraint(
            "cardinality(roles) >= 1 AND roles <@ ARRAY['user', 'admin']::varchar[]", name="roles"
        ),
        CheckConstraint("health_frequency IN ('daily', 'weekly')", name="health_frequency"),
        CheckConstraint("restock_email_days BETWEEN 8 AND 365", name="restock_email_days"),
        CheckConstraint("language IN ('fr', 'en')", name="language"),
        CheckConstraint(
            "NOT restock_emails_enabled OR email_verified_at IS NOT NULL",
            name="restock_emails_verified",
        ),
        # "Alice" and "alice" are the same username.
        Index("uq_users_username", func.lower(username), unique=True),
    )


class RefreshTokenRow(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime]


class SupplementRow(Base):
    __tablename__ = "supplements"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(2000))
    image_key: Mapped[str | None] = mapped_column(String(255))
    # The one its owner chose among those of the site. The photo wins over it.
    default_image: Mapped[str | None] = mapped_column(String(50))
    purchase_url: Mapped[str | None] = mapped_column(String(2048))
    affiliate_code: Mapped[str | None] = mapped_column(String(100))
    strength: Mapped[str | None] = mapped_column(String(100))
    dose_unit: Mapped[str] = mapped_column(String(20))
    timing: Mapped[str | None] = mapped_column(String(200))
    # Nutrition of one `dose_unit`, or of 100 g or 100 ml. All empty when it does not matter.
    energy_kcal: Mapped[Decimal | None]
    carbs: Mapped[Decimal | None]
    protein: Mapped[Decimal | None]
    fiber: Mapped[Decimal | None]
    fat: Mapped[Decimal | None]
    # Empty until an e-mail says to buy it again, and once enough of it has been bought.
    restock_emailed_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    # From the oldest to the current one, always read and written with the supplement.
    doses: Mapped[list[DoseRow]] = relationship(
        order_by="DoseRow.starts_on",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("purchase_url ~ '^https?://'", name="purchase_url_http"),
        CheckConstraint(
            "dose_unit IN ('capsule', 'tablet', 'gram', 'milliliter', 'scoop', 'drop', 'sachet')",
            name="dose_unit",
        ),
        CheckConstraint(
            "num_nonnulls(energy_kcal, carbs, protein, fat) IN (0, 4)"
            " AND (fiber IS NULL OR energy_kcal IS NOT NULL)",
            name="nutrition_complete",
        ),
        CheckConstraint(
            "least(energy_kcal, carbs, protein, fiber, fat) >= 0", name="nutrition_positive"
        ),
    )


_WEEK = "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"


class DoseRow(Base):
    __tablename__ = "doses"

    supplement_id: Mapped[UUID] = mapped_column(
        ForeignKey("supplements.id", ondelete="CASCADE"), primary_key=True
    )
    starts_on: Mapped[date] = mapped_column(primary_key=True)
    dose_amount: Mapped[Decimal]
    intakes_per_day: Mapped[int]
    # In the order of the week. The default serves the previous version, like those of `UserRow`.
    weekdays: Mapped[list[str]] = mapped_column(
        ARRAY(String(10)), server_default=f"{{{','.join(_WEEK)}}}"
    )
    # How many they are, for v0.7, which reads and writes it during the deployment. When the two do
    # not agree, v0.7 wrote the dose. The next version removes it.
    days_per_week: Mapped[int]

    __table_args__ = (
        CheckConstraint("dose_amount > 0", name="dose_amount_positive"),
        CheckConstraint("intakes_per_day >= 1", name="intakes_per_day_positive"),
        CheckConstraint(
            "cardinality(weekdays) BETWEEN 1 AND 7"
            f" AND weekdays <@ ARRAY[{', '.join(f"'{day}'" for day in _WEEK)}]::varchar[]",
            name="weekdays",
        ),
        CheckConstraint("days_per_week BETWEEN 1 AND 7", name="days_per_week_range"),
    )


class RestockRow(Base):
    __tablename__ = "restocks"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    supplement_id: Mapped[UUID] = mapped_column(
        ForeignKey("supplements.id", ondelete="CASCADE"), index=True
    )
    purchased_on: Mapped[date]
    quantity: Mapped[Decimal]
    reminded_at: Mapped[datetime | None]
    created_at: Mapped[datetime]

    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)


class RestockCalendarRow(Base):
    __tablename__ = "restock_calendars"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Readable, unlike the tokens of the other tables: every e-mail contains it again.
    token: Mapped[str] = mapped_column(String(64), unique=True)
    read_at: Mapped[datetime | None]
    file_date: Mapped[date | None]
    created_at: Mapped[datetime]

    __table_args__ = (CheckConstraint("char_length(token) >= 32", name="token_length"),)


class NotificationRow(Base):
    __tablename__ = "notifications"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    supplement_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("supplements.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime]
    read_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint("title <> ''", name="title_not_empty"),
        CheckConstraint("description <> ''", name="description_not_empty"),
        # Serves the notifications of a user, from newest to oldest.
        Index(None, "user_id", "created_at"),
    )


class FoodRow(Base):
    """What a meal is made of. Without an owner, it comes from the Ciqual table."""

    __tablename__ = "foods"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    ciqual_code: Mapped[str | None] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str | None] = mapped_column(String(200))
    search_text: Mapped[str] = mapped_column(String(500))
    unit: Mapped[str] = mapped_column(String(20))
    # Nutrition of 100 g, or of 100 ml. The fibre is optional on a label.
    energy_kcal: Mapped[Decimal]
    carbs: Mapped[Decimal]
    protein: Mapped[Decimal]
    fiber: Mapped[Decimal | None]
    fat: Mapped[Decimal]
    # In the same unit, for those that are counted, such as an egg.
    piece_weight: Mapped[Decimal | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("unit IN ('gram', 'milliliter')", name="unit"),
        CheckConstraint("piece_weight > 0", name="piece_weight_positive"),
        CheckConstraint("num_nonnulls(owner_id, ciqual_code) = 1", name="owner_or_ciqual"),
        CheckConstraint("energy_kcal BETWEEN 0 AND 900", name="energy_kcal_range"),
        CheckConstraint(
            "least(carbs, protein, fiber, fat) >= 0 "
            "AND greatest(carbs, protein, fiber, fat) <= 100",
            name="nutrients_range",
        ),
    )


class MealRow(Base):
    __tablename__ = "meals"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    # In the order chosen by the owner, always read and written with the meal.
    foods: Mapped[list[MealFoodRow]] = relationship(
        order_by="MealFoodRow.position",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    supplements: Mapped[list[MealSupplementRow]] = relationship(
        order_by="MealSupplementRow.position",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (CheckConstraint("name <> ''", name="name_not_empty"),)


class MealFoodRow(Base):
    __tablename__ = "meal_foods"

    meal_id: Mapped[UUID] = mapped_column(
        ForeignKey("meals.id", ondelete="CASCADE"), primary_key=True
    )
    food_id: Mapped[UUID] = mapped_column(
        ForeignKey("foods.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int]
    quantity: Mapped[Decimal]
    # How many of them make this quantity. Empty when it was weighed.
    pieces: Mapped[Decimal | None]

    # In the same query as the quantity, so that both always speak of the same unit.
    food: Mapped[FoodRow] = relationship(lazy="joined", innerjoin=True, viewonly=True)

    __table_args__ = (
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("pieces > 0", name="pieces_positive"),
    )
    __mapper_args__ = MAY_BE_GONE


class MealSupplementRow(Base):
    __tablename__ = "meal_supplements"

    meal_id: Mapped[UUID] = mapped_column(
        ForeignKey("meals.id", ondelete="CASCADE"), primary_key=True
    )
    supplement_id: Mapped[UUID] = mapped_column(
        ForeignKey("supplements.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int]
    quantity: Mapped[Decimal]

    # In the same query as the quantity, like the food of a `MealFoodRow`.
    supplement: Mapped[SupplementRow] = relationship(lazy="joined", innerjoin=True, viewonly=True)

    __table_args__ = (
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )
    __mapper_args__ = MAY_BE_GONE


class ExerciseRow(Base):
    """What a member calls an exercise, once, whatever the workouts it is in."""

    __tablename__ = "exercises"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    muscle: Mapped[str | None] = mapped_column(String(20))
    hidden: Mapped[bool]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint(
            "muscle IN ('chest', 'back', 'shoulders', 'traps', 'biceps', 'triceps', 'forearms',"
            " 'abs', 'quads', 'hamstrings', 'glutes', 'calves', 'other')",
            name="muscle",
        ),
        # Like the usernames: "Bench" and "bench" are the same exercise. Only in the list: one that
        # left it keeps its name and its history, next to a new one for another muscle.
        Index(
            "uq_exercises_owner_id_name",
            owner_id,
            func.lower(name),
            unique=True,
            postgresql_where=text("NOT hidden"),
        ),
    )


def _exercise_id() -> Mapped[UUID]:
    """Refuses to delete an exercise that is still used.

    Only at the end of the transaction: deleting an account deletes both, in any order.
    """
    return mapped_column(
        ForeignKey("exercises.id", deferrable=True, initially="DEFERRED"), index=True
    )


class WorkoutRow(Base):
    __tablename__ = "workouts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    # In the order chosen by the owner, always read and written with the workout.
    tasks: Mapped[list[WorkoutTaskRow]] = relationship(
        order_by="WorkoutTaskRow.position",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (CheckConstraint("name <> ''", name="name_not_empty"),)


class WorkoutTaskRow(Base):
    """One or more exercises done in one way. The method says what else it holds."""

    __tablename__ = "workout_tasks"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    workout_id: Mapped[UUID] = mapped_column(ForeignKey("workouts.id", ondelete="CASCADE"))
    position: Mapped[int]
    method: Mapped[str] = mapped_column(String(20))
    # Both for a group of exercises only, whose sets have no rest of their own.
    rounds: Mapped[int | None]
    rest_seconds: Mapped[int | None]

    exercises: Mapped[list[WorkoutExerciseRow]] = relationship(
        order_by="WorkoutExerciseRow.position",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        # Its index also serves the foreign key.
        UniqueConstraint("workout_id", "position"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint(
            "method IN ('classic', 'top_set', 'drop_set', 'bi_set', 'superset', 'circuit')",
            name="method",
        ),
        CheckConstraint(
            "num_nonnulls(rounds, rest_seconds)"
            " = CASE WHEN method IN ('bi_set', 'superset', 'circuit') THEN 2 ELSE 0 END",
            name="rounds_of_a_group",
        ),
        CheckConstraint("rounds BETWEEN 1 AND 50", name="rounds"),
        CheckConstraint("rest_seconds BETWEEN 0 AND 3600", name="rest_seconds"),
    )


class WorkoutExerciseRow(Base):
    __tablename__ = "workout_exercises"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("workout_tasks.id", ondelete="CASCADE"))
    position: Mapped[int]
    exercise_id: Mapped[UUID] = _exercise_id()
    # Written for v0.6, which reads it during the deployment. Nothing reads it here, and the next
    # version removes it.
    name: Mapped[str] = mapped_column(String(100))

    exercise: Mapped[ExerciseRow] = relationship(lazy="joined", innerjoin=True, viewonly=True)
    sets: Mapped[list[WorkoutSetRow]] = relationship(
        order_by="WorkoutSetRow.position",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("task_id", "position"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("name <> ''", name="name_not_empty"),
    )


class WorkoutSetRow(Base):
    __tablename__ = "workout_sets"

    exercise_id: Mapped[UUID] = mapped_column(
        ForeignKey("workout_exercises.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    # Empty at bodyweight.
    weight_kg: Mapped[Decimal | None]
    reps: Mapped[int]
    # The end of a range such as 8-12, whose start is `reps`.
    reps_max: Mapped[int | None]
    rest_seconds: Mapped[int | None]

    __table_args__ = (
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("weight_kg > 0", name="weight_positive"),
        CheckConstraint("reps BETWEEN 1 AND 1000", name="reps"),
        CheckConstraint("reps_max > reps AND reps_max <= 1000", name="reps_max"),
        CheckConstraint("rest_seconds BETWEEN 0 AND 3600", name="rest_seconds"),
    )


class WorkoutLogRow(Base):
    """What was really done on a day. It outlives the workout, of which it keeps the name."""

    __tablename__ = "workout_logs"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Empties when the workout is deleted.
    workout_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workouts.id", ondelete="SET NULL"), index=True
    )
    workout_name: Mapped[str] = mapped_column(String(100))
    done_on: Mapped[date]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    # Always read and written with the log.
    exercises: Mapped[list[WorkoutLogExerciseRow]] = relationship(
        order_by="(WorkoutLogExerciseRow.task_position, WorkoutLogExerciseRow.position)",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        # It also serves the foreign key, and the list from the newest to the oldest.
        Index(None, "owner_id", "done_on"),
        CheckConstraint("workout_name <> ''", name="workout_name_not_empty"),
    )


class WorkoutLogExerciseRow(Base):
    __tablename__ = "workout_log_exercises"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    log_id: Mapped[UUID] = mapped_column(ForeignKey("workout_logs.id", ondelete="CASCADE"))
    exercise_id: Mapped[UUID] = _exercise_id()
    task_position: Mapped[int]
    position: Mapped[int]
    # That of the task on that day. The workout can change its own afterwards.
    method: Mapped[str] = mapped_column(String(20))

    exercise: Mapped[ExerciseRow] = relationship(lazy="joined", innerjoin=True, viewonly=True)
    sets: Mapped[list[WorkoutLogSetRow]] = relationship(
        order_by="WorkoutLogSetRow.position",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("log_id", "task_position", "position"),
        CheckConstraint("task_position >= 1 AND position >= 1", name="positions_positive"),
        CheckConstraint(
            "method IN ('classic', 'top_set', 'drop_set', 'bi_set', 'superset', 'circuit')",
            name="method",
        ),
    )


class WorkoutLogSetRow(Base):
    __tablename__ = "workout_log_sets"

    log_exercise_id: Mapped[UUID] = mapped_column(
        ForeignKey("workout_log_exercises.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    # Empty at bodyweight.
    weight_kg: Mapped[Decimal | None]
    reps: Mapped[int]

    __table_args__ = (
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("weight_kg > 0", name="weight_positive"),
        CheckConstraint("reps BETWEEN 1 AND 1000", name="reps"),
    )


class ChartRow(Base):
    """What a chart shows. Its numbers are never stored: they come from the logs."""

    __tablename__ = "charts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    # Without it, the front end writes one from the settings.
    name: Mapped[str | None] = mapped_column(String(100))
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    # Always read and written with the chart.
    exercises: Mapped[list[ChartExerciseRow]] = relationship(
        order_by="ChartExerciseRow.position",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("name <> ''", name="name_not_empty"),
    )


class ChartExerciseRow(Base):
    __tablename__ = "chart_exercises"

    chart_id: Mapped[UUID] = mapped_column(
        ForeignKey("charts.id", ondelete="CASCADE"), primary_key=True
    )
    exercise_id: Mapped[UUID] = mapped_column(
        ForeignKey("exercises.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int]

    __table_args__ = (CheckConstraint("position >= 1", name="position_positive"),)
    __mapper_args__ = MAY_BE_GONE


class HealthChartRow(Base):
    """What a chart of the health entries shows. Its numbers are never stored either."""

    __tablename__ = "health_charts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    # Without it, the front end writes one from the settings.
    name: Mapped[str | None] = mapped_column(String(100))
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("name <> ''", name="name_not_empty"),
    )


class DietDayRow(Base):
    __tablename__ = "diet_days"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(2000))
    position: Mapped[int]
    # The default serves the previous version, like those of `UserRow`.
    kind: Mapped[str] = mapped_column(String(20), server_default="diet")
    # Empties when the workout is deleted. The day keeps its time.
    workout_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workouts.id", ondelete="SET NULL"), index=True
    )
    workout_time: Mapped[time | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    # Always read and written with the day.
    meals: Mapped[list[DietDayMealRow]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )
    # Not joined to the day: PostgreSQL cannot lock a row that may be missing.
    workout: Mapped[WorkoutRow | None] = relationship(lazy="selectin", viewonly=True)

    __table_args__ = (
        CheckConstraint("name <> ''", name="name_not_empty"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("kind IN ('diet', 'diet_and_training', 'training')", name="kind"),
        CheckConstraint(
            "(kind = 'diet') = (workout_time IS NULL) AND (kind <> 'diet' OR workout_id IS NULL)",
            name="workout_of_a_training_day",
        ),
    )


class DietDayMealRow(Base):
    __tablename__ = "diet_day_meals"

    diet_day_id: Mapped[UUID] = mapped_column(
        ForeignKey("diet_days.id", ondelete="CASCADE"), primary_key=True
    )
    meal_time: Mapped[time] = mapped_column(primary_key=True)
    meal_id: Mapped[UUID] = mapped_column(
        ForeignKey("meals.id", ondelete="CASCADE"), primary_key=True, index=True
    )

    meal: Mapped[MealRow] = relationship(lazy="joined", innerjoin=True, viewonly=True)

    __mapper_args__ = MAY_BE_GONE


class EmailLinkRow(Base):
    """A link sent by e-mail, to choose a new password or to confirm the address."""

    __tablename__ = "email_links"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime]

    __table_args__ = (
        CheckConstraint("purpose IN ('password_reset', 'email_verification')", name="purpose"),
    )


class DailyEmailsRow(Base):
    """How many e-mails were sent on a day.

    Refers to no account on purpose: deleting accounts must not give e-mails back.
    """

    __tablename__ = "daily_emails"

    day: Mapped[date] = mapped_column(primary_key=True)
    sent: Mapped[int]

    __table_args__ = (CheckConstraint("sent >= 1", name="sent_positive"),)


class FeedbackPostRow(Base):
    """An idea or a bug. It stays when its author leaves, without their name."""

    __tablename__ = "feedback_posts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    author_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    category: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(20))
    decline_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        CheckConstraint("category IN ('idea', 'bug')", name="category"),
        CheckConstraint("title <> ''", name="title_not_empty"),
        CheckConstraint("description <> ''", name="description_not_empty"),
        CheckConstraint("status IN ('pending', 'in_progress', 'done', 'declined')", name="status"),
        CheckConstraint("decline_reason IS NULL OR status = 'declined'", name="decline_reason"),
    )


class FeedbackVoteRow(Base):
    """Who voted for which post. The primary key allows one vote for each."""

    __tablename__ = "feedback_votes"

    post_id: Mapped[UUID] = mapped_column(
        ForeignKey("feedback_posts.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime]


_SCORES = "sleep_quality, digestion_quality, stress_level, pain_level, fatigue_level"


class HealthEntryRow(Base):
    __tablename__ = "health_entries"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    period: Mapped[str] = mapped_column(String(20))
    # The day, or the Monday of the week.
    starts_on: Mapped[date]
    weight_kg: Mapped[Decimal | None]
    sleep_minutes: Mapped[int | None]
    sleep_quality: Mapped[int | None]
    digestion_quality: Mapped[int | None]
    stress_level: Mapped[int | None]
    pain_level: Mapped[int | None]
    fatigue_level: Mapped[int | None]
    has_soreness: Mapped[bool | None]
    soreness_areas: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    __table_args__ = (
        # Its index also serves the foreign key, and the list from the newest to the oldest.
        UniqueConstraint("owner_id", "starts_on", "period"),
        CheckConstraint("period IN ('day', 'week')", name="period"),
        CheckConstraint(
            "period = 'day' OR EXTRACT(isodow FROM starts_on) = 1", name="week_starts_on_monday"
        ),
        CheckConstraint("weight_kg > 0 AND weight_kg <= 500", name="weight_kg"),
        CheckConstraint("sleep_minutes BETWEEN 0 AND 1440", name="sleep_minutes"),
        # Both functions ignore the scores that are not given.
        CheckConstraint(
            f"least({_SCORES}) >= 0 AND greatest({_SCORES}) <= 10",
            name="scores",
        ),
        CheckConstraint("soreness_areas IS NULL OR has_soreness IS TRUE", name="soreness_areas"),
        CheckConstraint("soreness_areas <> '' AND notes <> ''", name="texts_not_empty"),
        CheckConstraint(
            f"num_nonnulls(weight_kg, sleep_minutes, {_SCORES}, has_soreness, notes) >= 1",
            name="not_empty",
        ),
    )
