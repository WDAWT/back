"""The rules of docs/database.md hold in PostgreSQL, whatever the code above it does."""

from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime, time
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, text, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.sqlalchemy.models import (
    Base,
    ChartExerciseRow,
    ChartRow,
    DailyEmailsRow,
    DietDayMealRow,
    DietDayRow,
    DoseRow,
    EmailLinkRow,
    ExerciseRow,
    FeedbackPostRow,
    FeedbackVoteRow,
    FoodRow,
    HealthChartRow,
    HealthEntryRow,
    MealFoodRow,
    MealRow,
    MealSupplementRow,
    NotificationRow,
    RefreshTokenRow,
    RestockCalendarRow,
    RestockRow,
    SupplementRow,
    UserRow,
    WorkoutExerciseRow,
    WorkoutLogExerciseRow,
    WorkoutLogRow,
    WorkoutLogSetRow,
    WorkoutRow,
    WorkoutSetRow,
    WorkoutTaskRow,
)
from src.container import Container

NOW = datetime(2027, 1, 1, tzinfo=UTC)
ALICE = UUID(int=1)
MAGNESIUM = UUID(int=2)
SKYR = UUID(int=3)
BREAKFAST = UUID(int=4)
TRAINING_DAY = UUID(int=5)
BARCODES = UUID(int=6)
PUSH = UUID(int=9)
BENCH = UUID(int=10)
PLANNED_BENCH = UUID(int=11)
BENCH_PRESS = UUID(int=13)
NEW_YEAR = UUID(int=14)
DONE_BENCH = UUID(int=15)
WEEK = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
PROGRESS = UUID(int=16)


def user(**changes: object) -> UserRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "email": "bob@example.com",
        "username": "Bob",
        "password_hash": "hash",
        "roles": ["user"],
        "restock_reminders_enabled": False,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return UserRow(**values | changes)


def token(**changes: object) -> RefreshTokenRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "user_id": ALICE,
        "token_hash": uuid4().hex,
        "expires_at": NOW,
        "created_at": NOW,
    }
    return RefreshTokenRow(**values | changes)


def supplement(**changes: object) -> SupplementRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "name": "Creatine",
        "dose_unit": "gram",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return SupplementRow(**values | changes)


def dose(**changes: object) -> DoseRow:
    values: dict[str, object] = {
        "supplement_id": MAGNESIUM,
        "starts_on": date(2027, 1, 8),
        "dose_amount": Decimal("0.001"),
        "intakes_per_day": 1,
        "weekdays": WEEK,
        "days_per_week": 7,
    }
    return DoseRow(**values | changes)


def restock(**changes: object) -> RestockRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "supplement_id": MAGNESIUM,
        "purchased_on": date(2027, 1, 1),
        "quantity": Decimal(120),
        "created_at": NOW,
    }
    return RestockRow(**values | changes)


def notification(**changes: object) -> NotificationRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "user_id": ALICE,
        "title": "Magnésium",
        "description": "Bientôt à court",
        "created_at": NOW,
    }
    return NotificationRow(**values | changes)


def restock_calendar(**changes: object) -> RestockCalendarRow:
    values: dict[str, object] = {"user_id": ALICE, "token": 32 * "a", "created_at": NOW}
    return RestockCalendarRow(**values | changes)


def food(**changes: object) -> FoodRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "name": "Kéfir",
        "search_text": "kefir",
        "unit": "milliliter",
        "energy_kcal": Decimal(50),
        "carbs": Decimal(4),
        "protein": Decimal("3.5"),
        "fat": Decimal(2),
        "created_at": NOW,
        "updated_at": NOW,
    }
    return FoodRow(**values | changes)


def meal(**changes: object) -> MealRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "name": "Lunch",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return MealRow(**values | changes)


def meal_food(**changes: object) -> MealFoodRow:
    values = {"meal_id": BREAKFAST, "food_id": SKYR, "position": 1, "quantity": Decimal(150)}
    return MealFoodRow(**values | changes)


def meal_supplement(**changes: object) -> MealSupplementRow:
    values = {
        "meal_id": BREAKFAST,
        "supplement_id": MAGNESIUM,
        "position": 1,
        "quantity": Decimal(2),
    }
    return MealSupplementRow(**values | changes)


def diet_day(**changes: object) -> DietDayRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "name": "Rest day",
        "position": 1,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return DietDayRow(**values | changes)


def diet_day_meal(**changes: object) -> DietDayMealRow:
    values = {"diet_day_id": TRAINING_DAY, "meal_time": time(8), "meal_id": BREAKFAST}
    return DietDayMealRow(**values | changes)


def workout(**changes: object) -> WorkoutRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "name": "Legs",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return WorkoutRow(**values | changes)


def task(**changes: object) -> WorkoutTaskRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "workout_id": PUSH,
        "position": 2,
        "method": "classic",
    }
    return WorkoutTaskRow(**values | changes)


def group(**changes: object) -> WorkoutTaskRow:
    values: dict[str, object] = {"method": "circuit", "rounds": 3, "rest_seconds": 60}
    return task(**values | changes)


def exercise(**changes: object) -> ExerciseRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "name": "Dips",
        "hidden": False,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ExerciseRow(**values | changes)


def planned(**changes: object) -> WorkoutExerciseRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "task_id": BENCH,
        "position": 2,
        "exercise_id": BENCH_PRESS,
        "name": "Bench press",
    }
    return WorkoutExerciseRow(**values | changes)


def one_set(**changes: object) -> WorkoutSetRow:
    values: dict[str, object] = {"exercise_id": PLANNED_BENCH, "position": 1, "reps": 10}
    return WorkoutSetRow(**values | changes)


def log(**changes: object) -> WorkoutLogRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "workout_id": PUSH,
        "workout_name": "Push",
        "done_on": date(2027, 1, 1),
        "created_at": NOW,
        "updated_at": NOW,
    }
    return WorkoutLogRow(**values | changes)


def done(**changes: object) -> WorkoutLogExerciseRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "log_id": NEW_YEAR,
        "exercise_id": BENCH_PRESS,
        "task_position": 1,
        "position": 2,
        "method": "classic",
    }
    return WorkoutLogExerciseRow(**values | changes)


def one_done(**changes: object) -> WorkoutLogSetRow:
    values: dict[str, object] = {"log_exercise_id": DONE_BENCH, "position": 1, "reps": 10}
    return WorkoutLogSetRow(**values | changes)


def chart(**changes: object) -> ChartRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "position": 2,
        "settings": {"indicators": ["volume"]},
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ChartRow(**values | changes)


def chart_exercise(**changes: object) -> ChartExerciseRow:
    values: dict[str, object] = {"chart_id": PROGRESS, "exercise_id": BENCH_PRESS, "position": 1}
    return ChartExerciseRow(**values | changes)


def email_link(**changes: object) -> EmailLinkRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "user_id": ALICE,
        "purpose": "password_reset",
        "token_hash": uuid4().hex,
        "expires_at": NOW,
        "created_at": NOW,
    }
    return EmailLinkRow(**values | changes)


def post(**changes: object) -> FeedbackPostRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "author_id": ALICE,
        "category": "idea",
        "title": "Plan my week",
        "description": "One day for each day of the week.",
        "status": "pending",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return FeedbackPostRow(**values | changes)


def vote(**changes: object) -> FeedbackVoteRow:
    values: dict[str, object] = {"post_id": BARCODES, "user_id": ALICE, "created_at": NOW}
    return FeedbackVoteRow(**values | changes)


def health_entry(**changes: object) -> HealthEntryRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "period": "day",
        "starts_on": date(2027, 1, 1),
        "sleep_minutes": 440,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return HealthEntryRow(**values | changes)


def health_chart(**changes: object) -> HealthChartRow:
    values: dict[str, object] = {
        "id": uuid4(),
        "owner_id": ALICE,
        "position": 1,
        "settings": {"indicators": ["weight"]},
        "created_at": NOW,
        "updated_at": NOW,
    }
    return HealthChartRow(**values | changes)


SCORES = ("sleep_quality", "digestion_quality", "stress_level", "pain_level", "fatigue_level")
# January 1, 2027 is a Friday.
MONDAY = date(2027, 1, 4)


@pytest.fixture
async def session(container: Container) -> AsyncIterator[AsyncSession]:
    """Contains Alice and what she owns, one of each, and an idea of nobody.

    Nothing is committed.
    """
    async with AsyncSession(container.database.engine) as session:
        for row in (
            user(id=ALICE, email="alice@example.com", username="Alice"),
            supplement(id=MAGNESIUM, name="Magnesium", dose_unit="capsule"),
            dose(starts_on=date(2027, 1, 1)),
            food(id=SKYR, name="Skyr", search_text="skyr", unit="gram"),
            meal(id=BREAKFAST, name="Breakfast"),
            diet_day(id=TRAINING_DAY, name="Training day"),
            workout(id=PUSH, name="Push"),
            task(id=BENCH, position=1),
            exercise(id=BENCH_PRESS, name="Bench press"),
            planned(id=PLANNED_BENCH, position=1),
            log(id=NEW_YEAR),
            done(id=DONE_BENCH, position=1),
            chart(id=PROGRESS, position=1),
            post(id=BARCODES, title="Scan barcodes", author_id=None),
        ):
            session.add(row)
            await session.flush()
        session.expunge_all()
        yield session


@pytest.mark.parametrize(
    "row",
    [
        user(roles=["user", "admin"]),
        token(),
        supplement(purchase_url="https://shop.example/creatine"),
        dose(),
        dose(weekdays=["sunday"], days_per_week=1),
        # As v0.7 writes it.
        dose(weekdays=None, days_per_week=1),
        restock(quantity=Decimal("0.001")),
        notification(),
        notification(supplement_id=MAGNESIUM),
        supplement(energy_kcal=113, carbs=1.5, protein=24, fat=1.2),
        supplement(energy_kcal=0, carbs=0, protein=0, fiber=0, fat=0),
        food(),
        food(energy_kcal=900, carbs=0, protein=0, fiber=0, fat=100),
        food(owner_id=None, ciqual_code="A1", name_en="Kefir"),
        meal(description="Slowly"),
        meal_food(quantity=Decimal("0.001")),
        meal_supplement(),
        diet_day(),
        diet_day_meal(),
        diet_day_meal(meal_time=time(23, 59)),
        user(email_verified_at=NOW),
        email_link(),
        email_link(purpose="email_verification", revoked_at=NOW),
        DailyEmailsRow(day=NOW.date(), sent=1),
        post(),
        post(author_id=None, category="bug", status="done"),
        post(status="declined"),
        post(status="declined", decline_reason="Not the purpose of the site."),
        vote(),
        user(health_frequency="weekly", health_shared=False),
        health_entry(),
        health_entry(period="week", starts_on=MONDAY),
        health_entry(sleep_minutes=0, sleep_quality=0, digestion_quality=0, stress_level=0),
        health_entry(sleep_minutes=1440, pain_level=10, fatigue_level=10),
        health_entry(sleep_minutes=None, has_soreness=False),
        health_entry(sleep_minutes=None, weight_kg=Decimal("0.001")),
        health_entry(sleep_minutes=None, weight_kg=Decimal(500)),
        health_entry(sleep_minutes=None, notes="Tired"),
        health_entry(has_soreness=True),
        health_entry(has_soreness=True, soreness_areas="Legs"),
        workout(description="Twice a week"),
        *(task(method=method) for method in ("classic", "top_set", "drop_set")),
        *(group(method=method) for method in ("bi_set", "superset", "circuit")),
        group(rounds=1, rest_seconds=0),
        group(rounds=50, rest_seconds=3600),
        planned(),
        one_set(),
        exercise(muscle="chest", hidden=True),
        exercise(muscle="other"),
        one_set(reps=8, reps_max=12),
        one_set(reps=999, reps_max=1000),
        log(workout_id=None, done_on=date(2000, 1, 1)),
        # Twice on the same day.
        log(),
        done(),
        *(
            done(method=method)
            for method in ("top_set", "drop_set", "bi_set", "superset", "circuit")
        ),
        one_done(),
        one_done(position=2, reps=1, weight_kg=Decimal("0.001")),
        one_done(position=2, reps=1000, weight_kg=Decimal("22.5")),
        chart(name="Strength", settings={}),
        health_chart(name="Weight", settings={}),
        # Two charts can have the same position while their owner moves them.
        chart(position=1),
        chart_exercise(),
        one_set(position=2, reps=1, weight_kg=Decimal("0.001"), rest_seconds=0),
        one_set(position=2, reps=1000, weight_kg=Decimal("22.5"), rest_seconds=3600),
        diet_day(kind="diet"),
        diet_day(kind="diet_and_training", workout_id=PUSH, workout_time=time(18)),
        diet_day(kind="training", workout_id=PUSH, workout_time=time(0)),
        user(restock_email_days=8, language="en"),
        user(restock_emails_enabled=True, restock_email_days=365, email_verified_at=NOW),
        supplement(restock_emailed_at=NOW),
        restock_calendar(),
        restock_calendar(read_at=NOW, file_date=NOW.date()),
        # Their workout was deleted.
        diet_day(kind="diet_and_training", workout_time=time(18)),
        diet_day(kind="training", workout_time=time(18)),
    ],
)
async def test_accepts_a_valid_row(session: AsyncSession, row: Base) -> None:
    session.add(row)
    await session.flush()


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (user(email="alice@example.com"), "uq_users_email"),
        (user(email="Bob@example.com"), "ck_users_email_lowercase"),
        (user(username="ALICE"), "uq_users_username"),
        (user(username="Bo"), "ck_users_username_length"),
        (user(roles=[]), "ck_users_roles"),
        (user(roles=["user", "root"]), "ck_users_roles"),
        (token(user_id=uuid4()), "fk_refresh_tokens_user_id_users"),
        (supplement(name=""), "ck_supplements_name_not_empty"),
        (supplement(dose_unit="pill"), "ck_supplements_dose_unit"),
        (supplement(purchase_url="javascript:alert(1)"), "ck_supplements_purchase_url_http"),
        (dose(starts_on=date(2027, 1, 1)), "pk_doses"),
        (dose(dose_amount=Decimal(0)), "ck_doses_dose_amount_positive"),
        (dose(intakes_per_day=0), "ck_doses_intakes_per_day_positive"),
        (dose(days_per_week=0), "ck_doses_days_per_week_range"),
        (dose(days_per_week=8), "ck_doses_days_per_week_range"),
        (dose(weekdays=[]), "ck_doses_weekdays"),
        (dose(weekdays=["Monday"]), "ck_doses_weekdays"),
        (dose(weekdays=[*WEEK, "monday"]), "ck_doses_weekdays"),
        (restock(quantity=Decimal(0)), "ck_restocks_quantity_positive"),
        (notification(title=""), "ck_notifications_title_not_empty"),
        (notification(description=""), "ck_notifications_description_not_empty"),
        (supplement(energy_kcal=113), "ck_supplements_nutrition_complete"),
        (supplement(energy_kcal=1, carbs=1, protein=1), "ck_supplements_nutrition_complete"),
        (supplement(fiber=1), "ck_supplements_nutrition_complete"),
        (
            supplement(energy_kcal=1, carbs=1, protein=-1, fat=1),
            "ck_supplements_nutrition_positive",
        ),
        (food(name=""), "ck_foods_name_not_empty"),
        (food(unit="scoop"), "ck_foods_unit"),
        (food(owner_id=None), "ck_foods_owner_or_ciqual"),
        (food(ciqual_code="A1"), "ck_foods_owner_or_ciqual"),
        (food(owner_id=None, ciqual_code="1000"), "uq_foods_ciqual_code"),
        (food(energy_kcal=901), "ck_foods_energy_kcal_range"),
        (food(energy_kcal=-1), "ck_foods_energy_kcal_range"),
        (food(protein=Decimal("100.001")), "ck_foods_nutrients_range"),
        (food(fiber=-1), "ck_foods_nutrients_range"),
        (food(piece_weight=0), "ck_foods_piece_weight_positive"),
        (meal(name=""), "ck_meals_name_not_empty"),
        (meal_food(quantity=0), "ck_meal_foods_quantity_positive"),
        (meal_food(pieces=0), "ck_meal_foods_pieces_positive"),
        (meal_food(position=0), "ck_meal_foods_position_positive"),
        (meal_food(food_id=uuid4()), "fk_meal_foods_food_id_foods"),
        (meal_supplement(quantity=0), "ck_meal_supplements_quantity_positive"),
        (meal_supplement(position=0), "ck_meal_supplements_position_positive"),
        (diet_day(name=""), "ck_diet_days_name_not_empty"),
        (diet_day(position=0), "ck_diet_days_position_positive"),
        (diet_day_meal(meal_id=uuid4()), "fk_diet_day_meals_meal_id_meals"),
        (email_link(user_id=uuid4()), "fk_email_links_user_id_users"),
        (email_link(purpose="login"), "ck_email_links_purpose"),
        (DailyEmailsRow(day=NOW.date(), sent=0), "ck_daily_emails_sent_positive"),
        (post(author_id=uuid4()), "fk_feedback_posts_author_id_users"),
        (post(category="question"), "ck_feedback_posts_category"),
        (post(title=""), "ck_feedback_posts_title_not_empty"),
        (post(description=""), "ck_feedback_posts_description_not_empty"),
        (post(status="planned"), "ck_feedback_posts_status"),
        (post(status="done", decline_reason="Too late."), "ck_feedback_posts_decline_reason"),
        (vote(post_id=uuid4()), "fk_feedback_votes_post_id_feedback_posts"),
        (vote(user_id=uuid4()), "fk_feedback_votes_user_id_users"),
        (user(health_frequency="monthly"), "ck_users_health_frequency"),
        *((user(restock_email_days=days), "ck_users_restock_email_days") for days in (7, 366)),
        (user(language="de"), "ck_users_language"),
        (user(restock_emails_enabled=True), "ck_users_restock_emails_verified"),
        (restock_calendar(user_id=uuid4()), "fk_restock_calendars_user_id_users"),
        (restock_calendar(token=31 * "a"), "ck_restock_calendars_token_length"),
        (health_entry(owner_id=uuid4()), "fk_health_entries_owner_id_users"),
        (health_entry(period="month"), "ck_health_entries_period"),
        (health_entry(period="week"), "ck_health_entries_week_starts_on_monday"),
        (health_entry(weight_kg=0), "ck_health_entries_weight_kg"),
        (health_entry(weight_kg=Decimal("500.001")), "ck_health_entries_weight_kg"),
        (health_entry(sleep_minutes=-1), "ck_health_entries_sleep_minutes"),
        (health_entry(sleep_minutes=1441), "ck_health_entries_sleep_minutes"),
        *(
            (health_entry(**{name: score}), "ck_health_entries_scores")
            for name in SCORES
            for score in (-1, 11)
        ),
        # The wrong one is not hidden by another one.
        (health_entry(pain_level=11, stress_level=5), "ck_health_entries_scores"),
        (health_entry(soreness_areas="Legs"), "ck_health_entries_soreness_areas"),
        (
            health_entry(soreness_areas="Legs", has_soreness=False),
            "ck_health_entries_soreness_areas",
        ),
        (health_entry(has_soreness=True, soreness_areas=""), "ck_health_entries_texts_not_empty"),
        (health_entry(notes=""), "ck_health_entries_texts_not_empty"),
        (health_entry(sleep_minutes=None), "ck_health_entries_not_empty"),
        (workout(owner_id=uuid4()), "fk_workouts_owner_id_users"),
        (workout(name=""), "ck_workouts_name_not_empty"),
        (task(workout_id=uuid4()), "fk_workout_tasks_workout_id_workouts"),
        (task(position=0), "ck_workout_tasks_position_positive"),
        (task(position=1), "uq_workout_tasks_workout_id_position"),
        (task(method="giant_set"), "ck_workout_tasks_method"),
        *(
            (task(method=method, **{field: 3}), "ck_workout_tasks_rounds_of_a_group")
            for method in ("classic", "top_set", "drop_set")
            for field in ("rounds", "rest_seconds")
        ),
        *(
            (group(method=method, **{field: None}), "ck_workout_tasks_rounds_of_a_group")
            for method in ("bi_set", "superset", "circuit")
            for field in ("rounds", "rest_seconds")
        ),
        *((group(rounds=rounds), "ck_workout_tasks_rounds") for rounds in (0, 51)),
        *((group(rest_seconds=rest), "ck_workout_tasks_rest_seconds") for rest in (-1, 3601)),
        (planned(task_id=uuid4()), "fk_workout_exercises_task_id_workout_tasks"),
        (planned(position=0), "ck_workout_exercises_position_positive"),
        (planned(position=1), "uq_workout_exercises_task_id_position"),
        (planned(name=""), "ck_workout_exercises_name_not_empty"),
        (one_set(exercise_id=uuid4()), "fk_workout_sets_exercise_id_workout_exercises"),
        (one_set(position=0), "ck_workout_sets_position_positive"),
        (one_set(weight_kg=0), "ck_workout_sets_weight_positive"),
        *((one_set(reps=reps), "ck_workout_sets_reps") for reps in (0, 1001)),
        *((one_set(rest_seconds=rest), "ck_workout_sets_rest_seconds") for rest in (-1, 3601)),
        *((one_set(reps_max=reps), "ck_workout_sets_reps_max") for reps in (9, 10, 1001)),
        (exercise(owner_id=uuid4()), "fk_exercises_owner_id_users"),
        (exercise(name=""), "ck_exercises_name_not_empty"),
        (exercise(name="BENCH press"), "uq_exercises_owner_id_name"),
        # One that left the list can have the same name.
        (exercise(name="BENCH press", hidden=True, muscle="heart"), "ck_exercises_muscle"),
        (exercise(muscle="heart"), "ck_exercises_muscle"),
        (log(owner_id=uuid4()), "fk_workout_logs_owner_id_users"),
        (log(workout_id=uuid4()), "fk_workout_logs_workout_id_workouts"),
        (log(workout_name=""), "ck_workout_logs_workout_name_not_empty"),
        (done(log_id=uuid4()), "fk_workout_log_exercises_log_id_workout_logs"),
        (done(position=1), "uq_workout_log_exercises_log_id_task_position_position"),
        *(
            (done(**{field: 0}), "ck_workout_log_exercises_positions_positive")
            for field in ("task_position", "position")
        ),
        (done(method="back_off"), "ck_workout_log_exercises_method"),
        (
            one_done(log_exercise_id=uuid4()),
            "fk_workout_log_sets_log_exercise_id_workout_log_exercises",
        ),
        (one_done(position=0), "ck_workout_log_sets_position_positive"),
        (one_done(weight_kg=0), "ck_workout_log_sets_weight_positive"),
        *((one_done(reps=reps), "ck_workout_log_sets_reps") for reps in (0, 1001)),
        (chart(owner_id=uuid4()), "fk_charts_owner_id_users"),
        (chart(position=0), "ck_charts_position_positive"),
        (chart(name=""), "ck_charts_name_not_empty"),
        (health_chart(owner_id=uuid4()), "fk_health_charts_owner_id_users"),
        (health_chart(position=0), "ck_health_charts_position_positive"),
        (health_chart(name=""), "ck_health_charts_name_not_empty"),
        (chart_exercise(chart_id=uuid4()), "fk_chart_exercises_chart_id_charts"),
        (chart_exercise(exercise_id=uuid4()), "fk_chart_exercises_exercise_id_exercises"),
        (chart_exercise(position=0), "ck_chart_exercises_position_positive"),
        (diet_day(kind="rest"), "ck_diet_days_kind"),
        (
            diet_day(kind="training", workout_id=uuid4(), workout_time=time(18)),
            "fk_diet_days_workout_id_workouts",
        ),
        *(
            (diet_day(**wrong), "ck_diet_days_workout_of_a_training_day")
            for wrong in (
                {"workout_id": PUSH},
                {"workout_time": time(18)},
                {"workout_id": PUSH, "workout_time": time(18)},
                {"kind": "diet_and_training", "workout_id": PUSH},
                {"kind": "training", "workout_id": PUSH},
                {"kind": "training"},
            )
        ),
    ],
)
async def test_refuses_an_invalid_row(session: AsyncSession, row: Base, constraint: str) -> None:
    session.add(row)

    with pytest.raises(IntegrityError, match=f'"{constraint}"'):
        await session.flush()


@pytest.mark.parametrize(
    ("make", "constraint"),
    [(token, "uq_refresh_tokens_token_hash"), (email_link, "uq_email_links_token_hash")],
)
async def test_a_token_is_unique(
    session: AsyncSession, make: Callable[..., Base], constraint: str
) -> None:
    session.add_all([make(token_hash="same"), make(token_hash="same")])

    with pytest.raises(IntegrityError, match=constraint):
        await session.flush()


async def test_two_calendars_never_have_the_same_address(session: AsyncSession) -> None:
    session.add(user(id=UUID(int=8)))
    await session.flush()
    session.add_all([restock_calendar(), restock_calendar(user_id=UUID(int=8))])

    with pytest.raises(IntegrityError, match="uq_restock_calendars_token"):
        await session.flush()


async def test_nobody_votes_twice_for_the_same_post(session: AsyncSession) -> None:
    session.add(vote())
    await session.flush()
    session.expunge_all()
    session.add(vote())

    with pytest.raises(IntegrityError, match="pk_feedback_votes"):
        await session.flush()


async def test_one_health_entry_for_each_day_and_each_week(session: AsyncSession) -> None:
    session.add_all([health_entry(starts_on=MONDAY), health_entry(starts_on=date(2027, 1, 5))])
    # The week does not take the place of its first day.
    session.add(health_entry(starts_on=MONDAY, period="week"))
    await session.flush()
    session.add(health_entry(starts_on=MONDAY))

    with pytest.raises(IntegrityError, match="uq_health_entries_owner_id_starts_on_period"):
        await session.flush()


async def test_the_previous_version_still_creates_accounts(session: AsyncSession) -> None:
    """During a deployment, it writes its own columns only."""
    session.add(user(id=UUID(int=8)))
    await session.flush()
    session.expunge_all()

    created = await session.get_one(UserRow, UUID(int=8))

    assert (created.health_frequency, created.health_shared) == ("daily", True)
    assert (created.restock_emails_enabled, created.restock_email_days) == (False, 30)
    assert created.language == "fr"


async def test_the_previous_version_still_creates_days(session: AsyncSession) -> None:
    """Like for the accounts. `TRAINING_DAY` was written without the new columns."""
    created = await session.get_one(DietDayRow, TRAINING_DAY)

    assert (created.kind, created.workout_id, created.workout_time) == ("diet", None, None)


async def test_two_members_can_have_the_same_exercise(session: AsyncSession) -> None:
    session.add(user(id=UUID(int=8)))
    await session.flush()
    session.add(exercise(owner_id=UUID(int=8), name="Bench press"))
    await session.flush()


@pytest.mark.parametrize("unused", [WorkoutRow, WorkoutLogRow])
async def test_an_exercise_that_is_still_used_cannot_be_deleted(
    session: AsyncSession, unused: type[Base]
) -> None:
    """Whether it is planned or it was done: the history would be lost."""
    await session.execute(delete(unused))
    # At the end of the transaction, because an account is deleted with its exercises.
    await session.execute(delete(ExerciseRow))

    with pytest.raises(IntegrityError, match=r"fk_workout_(log_)?exercises_exercise_id_exercises"):
        await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_a_validated_workout_outlives_its_workout(session: AsyncSession) -> None:
    session.add(one_done())
    await session.flush()
    session.expunge_all()

    await session.delete(await session.get_one(WorkoutRow, PUSH))
    await session.flush()

    kept = await session.get_one(WorkoutLogRow, NEW_YEAR)
    assert (kept.workout_id, kept.workout_name) == (None, "Push")
    [bench] = kept.exercises
    assert (bench.exercise.name, len(bench.sets)) == ("Bench press", 1)


async def test_a_day_outlives_its_workout(session: AsyncSession) -> None:
    day = UUID(int=12)
    session.add(
        diet_day(id=day, kind="diet_and_training", workout_id=PUSH, workout_time=time(18, 30))
    )
    await session.flush()
    session.expunge_all()

    await session.delete(await session.get_one(WorkoutRow, PUSH))
    await session.flush()

    kept = await session.get_one(DietDayRow, day)
    assert (kept.kind, kept.workout_id, kept.workout_time) == (
        "diet_and_training",
        None,
        time(18, 30),
    )


async def test_deleting_deletes_everything_that_depends_on_it(session: AsyncSession) -> None:
    outlive_accounts = {"daily_emails", "feedback_posts"}

    async def count() -> dict[str, int]:
        """Without the foods of the catalogue, which nobody owns."""
        return {
            name: await session.scalar(
                select(func.count())
                .select_from(table)
                .where(FoodRow.owner_id.is_not(None) if name == "foods" else true())
            )
            or 0
            for name, table in Base.metadata.tables.items()
            if name not in outlive_accounts
        }

    async def remove(row_type: type[Base], row_id: UUID) -> None:
        await session.delete(await session.get_one(row_type, row_id))
        await session.flush()

    session.add_all(
        [
            *(token(), restock(), notification(supplement_id=MAGNESIUM), notification()),
            *(meal_food(), meal_supplement(), diet_day_meal(), diet_day_meal(meal_time=time(20))),
            *(email_link(), vote(), health_entry(), one_set(), restock_calendar()),
            *(one_done(), chart_exercise(), health_chart()),
        ]
    )
    await session.flush()
    session.expunge_all()
    everything = await count()
    assert set(everything.values()) == {1, 2}

    await remove(SupplementRow, MAGNESIUM)
    without_magnesium = everything | {
        "supplements": 0,
        "doses": 0,
        "restocks": 0,
        "notifications": 1,
        "meal_supplements": 0,
    }
    assert await count() == without_magnesium

    await remove(FoodRow, SKYR)
    without_skyr = without_magnesium | {"foods": 0, "meal_foods": 0}
    assert await count() == without_skyr

    await remove(MealRow, BREAKFAST)
    without_breakfast = without_skyr | {"meals": 0, "diet_day_meals": 0}
    assert await count() == without_breakfast

    await remove(WorkoutTaskRow, BENCH)
    of_the_task = "workout_tasks", "workout_exercises", "workout_sets"
    without_bench = without_breakfast | dict.fromkeys(of_the_task, 0)
    assert await count() == without_bench

    await remove(WorkoutRow, PUSH)
    assert await count() == without_bench | {"workouts": 0}

    await remove(WorkoutLogRow, NEW_YEAR)
    of_the_log = "workout_logs", "workout_log_exercises", "workout_log_sets"
    without_logs = without_bench | dict.fromkeys(("workouts", *of_the_log), 0)
    assert await count() == without_logs

    # Nothing uses it any more. The chart stays, with one exercise less.
    await remove(ExerciseRow, BENCH_PRESS)
    assert await count() == without_logs | {"exercises": 0, "chart_exercises": 0}

    await remove(UserRow, ALICE)
    assert set((await count()).values()) == {0}
    assert await session.scalar(select(func.count()).select_from(FoodRow)) == 3323


async def test_a_post_outlives_its_author_but_not_its_votes(session: AsyncSession) -> None:
    async def posts() -> dict[str, UUID | None]:
        rows = await session.execute(select(FeedbackPostRow.title, FeedbackPostRow.author_id))
        return {row.title: row.author_id for row in rows}

    session.add(DailyEmailsRow(day=NOW.date(), sent=7))
    session.add(post(id=UUID(int=7), title="Plan my week"))
    await session.flush()
    session.add_all([vote(), vote(post_id=UUID(int=7))])
    await session.flush()
    session.expunge_all()

    await session.delete(await session.get_one(FeedbackPostRow, BARCODES))
    await session.flush()
    assert await posts() == {"Plan my week": ALICE}
    assert await session.scalar(select(func.count()).select_from(FeedbackVoteRow)) == 1

    await session.delete(await session.get_one(UserRow, ALICE))
    await session.flush()
    assert await posts() == {"Plan my week": None}
    assert await session.scalar(select(func.count()).select_from(FeedbackVoteRow)) == 0
    assert await session.scalar(select(DailyEmailsRow.sent)) == 7


async def test_deleting_an_account_deletes_all_that_it_owns(session: AsyncSession) -> None:
    session.add_all([meal_food(), meal_supplement(), diet_day_meal(), one_set()])
    session.add_all([one_done(), chart_exercise()])
    session.add(diet_day(kind="training", workout_id=PUSH, workout_time=time(18)))
    await session.flush()
    session.expunge_all()

    await session.delete(await session.get_one(UserRow, ALICE))
    await session.flush()
    # The exercises went with what uses them.
    await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    for row_type in (
        *(MealRow, MealFoodRow, MealSupplementRow, DietDayRow, DietDayMealRow, SupplementRow),
        *(WorkoutRow, WorkoutTaskRow, WorkoutExerciseRow, WorkoutSetRow, ExerciseRow),
        *(WorkoutLogRow, WorkoutLogExerciseRow, WorkoutLogSetRow, ChartRow, ChartExerciseRow),
    ):
        assert await session.scalar(select(func.count()).select_from(row_type)) == 0, row_type
    left = await session.scalars(select(FoodRow.owner_id).distinct())
    assert left.all() == [None]
