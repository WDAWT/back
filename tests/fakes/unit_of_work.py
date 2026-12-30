"""A database in memory, with the same promises as the real one."""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime
from statistics import fmean
from typing import Self
from uuid import UUID

from src.domain.exceptions import (
    EmailTakenError,
    ExerciseExistsError,
    HealthEntryExistsError,
    NotFoundError,
    UsernameTakenError,
)
from src.domain.model.chart import Chart
from src.domain.model.chart_data import Lift, Trace, Track, estimated_strength
from src.domain.model.diet_day import DayMeal, DayWorkout, DietDay, in_order
from src.domain.model.email_link import EmailLink, LinkPurpose
from src.domain.model.exercise import Exercise, ExerciseSummary, LoggedSet
from src.domain.model.feedback import (
    FeedbackCategory,
    FeedbackFilter,
    FeedbackPost,
    FeedbackSort,
    FeedbackStatus,
    FeedbackView,
)
from src.domain.model.food import Food
from src.domain.model.health_chart import HealthChart
from src.domain.model.health_entry import HealthEntry, HealthPeriod
from src.domain.model.meal import Meal, MealSupplement
from src.domain.model.notification import Notification
from src.domain.model.page import Page
from src.domain.model.restock import Restock
from src.domain.model.restock_calendar import RestockCalendar
from src.domain.model.supplement import Supplement
from src.domain.model.token import RefreshToken
from src.domain.model.user import Profile, User
from src.domain.model.workout import PlannedExercise, TrainingMethod, Workout
from src.domain.model.workout_log import (
    Before,
    Best,
    LastTime,
    LiftMethod,
    LoggedExercise,
    Performance,
    WorkoutLog,
)
from src.domain.ports.chart_repository import ChartRepository
from src.domain.ports.daily_email_repository import DailyEmailRepository
from src.domain.ports.diet_day_repository import DietDayRepository
from src.domain.ports.email_link_repository import EmailLinkRepository
from src.domain.ports.exercise_repository import ExerciseRepository
from src.domain.ports.feedback_repository import FeedbackRepository
from src.domain.ports.food_repository import FoodRepository
from src.domain.ports.health_chart_repository import HealthChartRepository
from src.domain.ports.health_entry_repository import HealthEntryRepository
from src.domain.ports.meal_repository import MealRepository
from src.domain.ports.notification_repository import NotificationRepository
from src.domain.ports.refresh_token_repository import RefreshTokenRepository
from src.domain.ports.restock_calendar_repository import RestockCalendarRepository
from src.domain.ports.restock_repository import RestockRepository
from src.domain.ports.supplement_repository import SupplementRepository
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.ports.user_repository import UserRepository
from src.domain.ports.workout_log_repository import WorkoutLogRepository
from src.domain.ports.workout_repository import WorkoutRepository


class InMemoryUserRepository(UserRepository):
    def __init__(
        self,
        users: dict[UUID, User],
        supplements: dict[UUID, Supplement],
        meals: dict[UUID, Meal],
        diet_days: dict[UUID, DietDay],
        posts: dict[UUID, FeedbackPost],
        votes: set[tuple[UUID, UUID]],
    ) -> None:
        self._users = users
        self._posts, self._votes = posts, votes
        self._owned = supplements, meals, diet_days

    async def get(self, user_id: UUID) -> User | None:
        return self._users.get(user_id)

    async def lock(self, user_id: UUID) -> User:
        if user_id not in self._users:
            raise NotFoundError("User not found")
        return self._users[user_id]

    async def get_by_email(self, email: str) -> User | None:
        return next((user for user in self._users.values() if user.email == email), None)

    async def with_restock_emails(self) -> list[UUID]:
        return [user.id for user in self._users.values() if user.restock_emails_enabled]

    async def add(self, user: User) -> None:
        for other in self._users.values():
            if other.id != user.id and other.email == user.email:
                raise EmailTakenError
            if other.id != user.id and other.username.lower() == user.username.lower():
                raise UsernameTakenError
        self._users[user.id] = user

    async def update(self, user: User) -> None:
        await self.add(user)

    async def get_by_username(self, username: str) -> User | None:
        found = (user for user in self._users.values() if user.username.lower() == username.lower())
        return next(found, None)

    async def get_all(self, user_ids: Collection[UUID]) -> list[User]:
        return [user for user in self._users.values() if user.id in user_ids]

    async def profile(self, user_id: UUID) -> Profile | None:
        user = self._users.get(user_id)
        return None if user is None else self._profile(user)

    async def page(self, limit: int, offset: int) -> Page[Profile]:
        users = sorted(self._users.values(), key=lambda user: user.username.lower())
        return Page([self._profile(user) for user in users[offset : offset + limit]], len(users))

    def _profile(self, user: User) -> Profile:
        supplements, meals, diet_days = [
            sum(each.owner_id == user.id for each in owned.values()) for owned in self._owned
        ]
        return Profile(user, supplements, meals, diet_days)

    async def delete(self, user_id: UUID) -> None:
        self._users.pop(user_id, None)
        for post in list(self._posts.values()):
            if post.author_id == user_id:
                self._posts[post.id] = replace(post, author_id=None)
        self._votes -= {vote for vote in self._votes if vote[1] == user_id}


class InMemoryRefreshTokenRepository(RefreshTokenRepository):
    """Forgets the revoked tokens, which cannot be used any more."""

    def __init__(self, tokens: dict[str, RefreshToken]) -> None:
        self._tokens = tokens

    async def add(self, token: RefreshToken) -> None:
        self._tokens[token.token_hash] = token

    async def find_user(self, token_hash: str, now: datetime) -> UUID | None:
        token = self._tokens.get(token_hash)
        return token.user_id if token is not None and token.expires_at > now else None

    async def revoke(self, token_hash: str, now: datetime) -> bool:
        token = self._tokens.pop(token_hash, None)
        return token is not None and token.expires_at > now

    async def revoke_all(self, user_id: UUID, now: datetime) -> None:
        self._delete({t.token_hash for t in self._tokens.values() if t.user_id == user_id})

    async def delete_expired(self, user_id: UUID, now: datetime) -> None:
        self._delete(
            {
                token.token_hash
                for token in self._tokens.values()
                if token.user_id == user_id and token.expires_at <= now
            }
        )

    def _delete(self, hashes: set[str]) -> None:
        for token_hash in hashes:
            del self._tokens[token_hash]


class InMemorySupplementRepository(SupplementRepository):
    def __init__(
        self,
        supplements: dict[UUID, Supplement],
        users: dict[UUID, User],
        restocks: dict[UUID, Restock],
        notifications: dict[UUID, Notification],
        meals: dict[UUID, Meal],
    ) -> None:
        self._meals = meals
        self._supplements = supplements
        self._users = users
        self._restocks = restocks
        self._notifications = notifications

    async def get(self, supplement_id: UUID) -> Supplement | None:
        return self._supplements.get(supplement_id)

    async def lock(self, supplement_id: UUID) -> Supplement:
        if supplement_id not in self._supplements:
            raise NotFoundError("Supplement not found")
        return self._supplements[supplement_id]

    async def hold(self, supplement_ids: Collection[UUID]) -> list[Supplement]:
        return [each for each in self._supplements.values() if each.id in supplement_ids]

    async def of_owner(self, owner_id: UUID) -> list[Supplement]:
        return [each for each in self._supplements.values() if each.owner_id == owner_id]

    async def with_reminders(self) -> list[Supplement]:
        return [
            each
            for each in self._supplements.values()
            if self._users[each.owner_id].restock_reminders_enabled
        ]

    async def mark_emailed(self, moments: Mapping[UUID, datetime | None]) -> None:
        for supplement_id, moment in moments.items():
            supplement = self._supplements[supplement_id]
            self._supplements[supplement_id] = replace(supplement, restock_emailed_at=moment)

    async def add(self, supplement: Supplement) -> None:
        self._supplements[supplement.id] = supplement

    async def update(self, supplement: Supplement) -> None:
        self._supplements[supplement.id] = supplement

    async def delete(self, supplement_id: UUID) -> None:
        self._supplements.pop(supplement_id, None)
        for restock in list(self._restocks.values()):
            if restock.supplement_id == supplement_id:
                del self._restocks[restock.id]
        for notification in list(self._notifications.values()):
            if notification.supplement_id == supplement_id:
                del self._notifications[notification.id]
        for meal in list(self._meals.values()):
            left = tuple(each for each in meal.supplements if each.supplement_id != supplement_id)
            self._meals[meal.id] = replace(meal, supplements=left)


class InMemoryRestockRepository(RestockRepository):
    def __init__(self, restocks: dict[UUID, Restock], supplements: dict[UUID, Supplement]) -> None:
        self._restocks = restocks
        self._supplements = supplements

    async def lock(self, restock_id: UUID) -> Restock:
        if restock_id not in self._restocks:
            raise NotFoundError("Restock not found")
        return self._restocks[restock_id]

    async def of_supplement(self, supplement_id: UUID) -> list[Restock]:
        return self._latest_first({supplement_id})

    async def of_owner(self, owner_id: UUID) -> list[Restock]:
        return self._latest_first(
            {each.id for each in self._supplements.values() if each.owner_id == owner_id}
        )

    def _latest_first(self, supplement_ids: set[UUID]) -> list[Restock]:
        return sorted(
            (each for each in self._restocks.values() if each.supplement_id in supplement_ids),
            key=lambda restock: (restock.purchased_on, restock.created_at),
            reverse=True,
        )

    async def add(self, restock: Restock) -> None:
        self._restocks[restock.id] = restock

    async def mark_reminded(self, restock_id: UUID, now: datetime) -> bool:
        restock = self._restocks.get(restock_id)
        if restock is None or restock.reminded_at is not None:
            return False
        self._restocks[restock_id] = replace(restock, reminded_at=now)
        return True

    async def delete(self, restock_id: UUID) -> None:
        self._restocks.pop(restock_id, None)


class InMemoryRestockCalendarRepository(RestockCalendarRepository):
    def __init__(self, calendars: dict[UUID, RestockCalendar]) -> None:
        self._calendars = calendars

    async def get(self, user_id: UUID) -> RestockCalendar | None:
        return self._calendars.get(user_id)

    async def get_by_token(self, token: str) -> RestockCalendar | None:
        return next((each for each in self._calendars.values() if each.token == token), None)

    async def lock(self, user_id: UUID) -> RestockCalendar:
        if user_id not in self._calendars:
            raise NotFoundError("Calendar not found")
        return self._calendars[user_id]

    async def add(self, calendar: RestockCalendar) -> None:
        self._calendars[calendar.user_id] = calendar

    async def update(self, calendar: RestockCalendar) -> None:
        self._calendars[calendar.user_id] = calendar


class InMemoryNotificationRepository(NotificationRepository):
    def __init__(self, notifications: dict[UUID, Notification]) -> None:
        self._notifications = notifications

    async def lock(self, notification_id: UUID) -> Notification:
        if notification_id not in self._notifications:
            raise NotFoundError("Notification not found")
        return self._notifications[notification_id]

    async def page(
        self, user_id: UUID, *, unread_only: bool, limit: int, offset: int
    ) -> Page[Notification]:
        found = sorted(
            (
                each
                for each in self._notifications.values()
                if each.user_id == user_id and not (unread_only and each.read_at)
            ),
            key=lambda notification: notification.created_at,
            reverse=True,
        )
        return Page(found[offset : offset + limit], len(found))

    async def count_unread(self, user_id: UUID) -> int:
        return (await self.page(user_id, unread_only=True, limit=0, offset=0)).total

    async def add(self, notification: Notification) -> None:
        self._notifications[notification.id] = notification

    async def update(self, notification: Notification) -> None:
        self._notifications[notification.id] = notification

    async def delete(self, notification_id: UUID) -> None:
        self._notifications.pop(notification_id, None)


class InMemoryFoodRepository(FoodRepository):
    def __init__(self, foods: dict[UUID, Food], meals: dict[UUID, Meal]) -> None:
        self._foods = foods
        self._meals = meals

    async def lock(self, food_id: UUID) -> Food:
        if food_id not in self._foods:
            raise NotFoundError("Food not found")
        return self._foods[food_id]

    async def hold(self, food_ids: Collection[UUID]) -> list[Food]:
        return [food for food in self._foods.values() if food.id in food_ids]

    async def of_owner(self, owner_id: UUID) -> list[Food]:
        return [food for food in self._foods.values() if food.owner_id == owner_id]

    async def search(
        self, words: Sequence[Collection[str]], owner_id: UUID, limit: int
    ) -> list[Food]:
        found = [
            food
            for food in self._foods.values()
            if food.owner_id in (None, owner_id)
            and all(any(f" {form}" in f" {food.search_text}" for form in forms) for forms in words)
        ]
        return found[:limit]

    async def add(self, food: Food) -> None:
        self._foods[food.id] = food

    async def update(self, food: Food) -> None:
        self._foods[food.id] = food

    async def delete(self, food_id: UUID) -> None:
        self._foods.pop(food_id, None)
        for meal in list(self._meals.values()):
            left = tuple(each for each in meal.foods if each.food.id != food_id)
            self._meals[meal.id] = replace(meal, foods=left)


class InMemoryMealRepository(MealRepository):
    """Reads the foods and the supplements as they are now, like the real one."""

    def __init__(
        self,
        meals: dict[UUID, Meal],
        foods: dict[UUID, Food],
        supplements: dict[UUID, Supplement],
        diet_days: dict[UUID, DietDay],
    ) -> None:
        self._meals = meals
        self._foods = foods
        self._supplements = supplements
        self._diet_days = diet_days

    async def get(self, meal_id: UUID) -> Meal | None:
        return self.read(self._meals[meal_id]) if meal_id in self._meals else None

    async def lock(self, meal_id: UUID) -> Meal:
        if meal_id not in self._meals:
            raise NotFoundError("Meal not found")
        return self.read(self._meals[meal_id])

    async def hold(self, meal_ids: Collection[UUID]) -> list[Meal]:
        return [self.read(meal) for meal in self._meals.values() if meal.id in meal_ids]

    async def of_owner(self, owner_id: UUID) -> list[Meal]:
        return [self.read(meal) for meal in self._meals.values() if meal.owner_id == owner_id]

    async def use_food(self, food_id: UUID) -> bool:
        return any(each.food.id == food_id for meal in self._meals.values() for each in meal.foods)

    async def use_supplement(self, supplement_id: UUID) -> bool:
        return any(
            each.supplement_id == supplement_id
            for meal in self._meals.values()
            for each in meal.supplements
        )

    async def add(self, meal: Meal) -> None:
        self._meals[meal.id] = meal

    async def update(self, meal: Meal) -> None:
        self._meals[meal.id] = meal

    async def delete(self, meal_id: UUID) -> None:
        self._meals.pop(meal_id, None)
        for day in list(self._diet_days.values()):
            left = tuple(each for each in day.meals if each.meal.id != meal_id)
            self._diet_days[day.id] = replace(day, meals=left)

    def read(self, meal: Meal) -> Meal:
        return replace(
            meal,
            foods=tuple(replace(each, food=self._foods[each.food.id]) for each in meal.foods),
            supplements=tuple(
                MealSupplement.of(self._supplements[each.supplement_id], each.quantity)
                for each in meal.supplements
            ),
        )


class InMemoryExerciseRepository(ExerciseRepository):
    def __init__(
        self,
        exercises: dict[UUID, Exercise],
        workouts: dict[UUID, Workout],
        logs: dict[UUID, WorkoutLog],
    ) -> None:
        self._exercises = exercises
        self._workouts = workouts
        self._logs = logs

    async def get(self, exercise_id: UUID) -> Exercise | None:
        return self._exercises.get(exercise_id)

    async def lock(self, exercise_id: UUID) -> Exercise:
        if exercise_id not in self._exercises:
            raise NotFoundError("Exercise not found")
        return self._exercises[exercise_id]

    async def hold_own(self, owner_id: UUID, exercise_ids: Collection[UUID]) -> list[Exercise]:
        return [each for each in await self.of_owner(owner_id) if each.id in exercise_ids]

    async def of_owner(self, owner_id: UUID) -> list[Exercise]:
        return [each for each in self._exercises.values() if each.owner_id == owner_id]

    async def lock_all(self, owner_id: UUID) -> list[Exercise]:
        return [each for each in self._exercises.values() if each.owner_id == owner_id]

    async def summaries(self, owner_id: UUID) -> list[ExerciseSummary]:
        own = [each for each in await self.lock_all(owner_id) if not each.hidden]
        return [self._summary(each) for each in sorted(own, key=lambda each: each.name.lower())]

    def _summary(self, exercise: Exercise) -> ExerciseSummary:
        days, sets = [], list[LoggedSet]()
        for log in self._logs.values():
            done = [each for _, each in log.exercises if each.exercise_id == exercise.id]
            if done:
                days.append(log.done_on)
                sets += [one for each in done for one in each.sets]
        return ExerciseSummary(
            exercise,
            workouts=tuple(
                workout.name
                for workout in self._workouts.values()
                if any(e.exercise_id == exercise.id for t in workout.tasks for e in t.exercises)
            ),
            times_done=len(days),
            last_done_on=max(days, default=None),
            best=max(sets, key=lambda each: each.rank, default=None),
        )

    async def named(self, owner_id: UUID, names: Collection[str]) -> dict[str, list[Exercise]]:
        own = sorted(await self.of_owner(owner_id), key=lambda each: each.updated_at, reverse=True)
        own.sort(key=lambda each: each.hidden)
        found = {name: [e for e in own if e.name.lower() == name.lower()] for name in names}
        return {name: exercises for name, exercises in found.items() if exercises}

    async def is_planned(self, exercise_id: UUID) -> bool:
        return any(
            each.exercise_id == exercise_id
            for workout in self._workouts.values()
            for task in workout.tasks
            for each in task.exercises
        )

    async def was_done(self, exercise_id: UUID) -> bool:
        return any(
            each.exercise_id == exercise_id
            for log in self._logs.values()
            for _, each in log.exercises
        )

    async def add(self, exercise: Exercise) -> None:
        self._check_name(exercise)
        self._exercises[exercise.id] = exercise

    async def update(self, exercise: Exercise) -> None:
        self._check_name(exercise)
        self._exercises[exercise.id] = exercise

    async def replace(self, exercise_id: UUID, by: UUID) -> None:
        def moved[Used: (PlannedExercise, LoggedExercise)](each: Used) -> Used:
            return replace(each, exercise_id=by) if each.exercise_id == exercise_id else each

        for workout in list(self._workouts.values()):
            tasks = (
                replace(task, exercises=tuple(map(moved, task.exercises))) for task in workout.tasks
            )
            self._workouts[workout.id] = replace(workout, tasks=tuple(tasks))
        for log in list(self._logs.values()):
            done = (
                replace(task, exercises=tuple(map(moved, task.exercises))) for task in log.tasks
            )
            self._logs[log.id] = replace(log, tasks=tuple(done))

    async def delete(self, exercise_id: UUID) -> None:
        self._exercises.pop(exercise_id, None)

    def _check_name(self, exercise: Exercise) -> None:
        for each in self._exercises.values():
            if (
                each.id != exercise.id
                and not (each.hidden or exercise.hidden)
                and each.owner_id == exercise.owner_id
                and each.name.lower() == exercise.name.lower()
            ):
                raise ExerciseExistsError


class InMemoryWorkoutRepository(WorkoutRepository):
    """Reads the exercises as they are now, like the real one."""

    def __init__(self, workouts: dict[UUID, Workout], exercises: dict[UUID, Exercise]) -> None:
        self._workouts = workouts
        self._exercises = exercises

    async def get(self, workout_id: UUID) -> Workout | None:
        return self.read(self._workouts[workout_id]) if workout_id in self._workouts else None

    async def lock(self, workout_id: UUID) -> Workout:
        if workout_id not in self._workouts:
            raise NotFoundError("Workout not found")
        return self.read(self._workouts[workout_id])

    async def hold(self, workout_ids: Collection[UUID]) -> list[Workout]:
        return [self.read(each) for each in self._workouts.values() if each.id in workout_ids]

    async def of_owner(self, owner_id: UUID) -> list[Workout]:
        return [self.read(each) for each in self._workouts.values() if each.owner_id == owner_id]

    def read(self, workout: Workout) -> Workout:
        def named(each: PlannedExercise) -> PlannedExercise:
            exercise = None if each.exercise_id is None else self._exercises[each.exercise_id]
            # A test can save a workout without its exercises.
            if exercise is None:
                return each
            return replace(each, name=exercise.name, muscle=exercise.muscle)

        tasks = (
            replace(task, exercises=tuple(map(named, task.exercises))) for task in workout.tasks
        )
        return replace(workout, tasks=tuple(tasks))

    async def add(self, workout: Workout) -> None:
        self._workouts[workout.id] = workout

    async def update(self, workout: Workout) -> None:
        self._workouts[workout.id] = workout

    async def delete(self, workout_id: UUID) -> None:
        self._workouts.pop(workout_id, None)


class InMemoryWorkoutLogRepository(WorkoutLogRepository):
    """Reads the exercises as they are now, like the real one."""

    def __init__(
        self,
        logs: dict[UUID, WorkoutLog],
        exercises: dict[UUID, Exercise],
        workouts: dict[UUID, Workout],
    ) -> None:
        self._logs = logs
        self._exercises = exercises
        self._workouts = workouts

    async def get(self, log_id: UUID) -> WorkoutLog | None:
        return self._read(self._logs[log_id]) if log_id in self._logs else None

    async def lock(self, log_id: UUID) -> WorkoutLog:
        if log_id not in self._logs:
            raise NotFoundError("Validated workout not found")
        return self._read(self._logs[log_id])

    async def page(
        self,
        owner_id: UUID,
        limit: int,
        offset: int,
        *,
        workout_id: UUID | None = None,
        workout_name: str | None = None,
    ) -> Page[WorkoutLog]:
        wanted = [
            self._read(log)
            for log in reversed(self._in_time(owner_id))
            if workout_id in (None, self._read(log).workout_id)
            and workout_name in (None, log.workout_name)
        ]
        return Page(wanted[offset : offset + limit], len(wanted))

    async def workout_names(self, owner_id: UUID) -> list[str]:
        return sorted({log.workout_name for log in self._in_time(owner_id)}, key=str.lower)

    async def before(self, logs: Sequence[WorkoutLog]) -> dict[UUID, Before]:
        found = {}
        for log in logs:
            everything = self._in_time(log.owner_id)
            earlier = everything[: [each.id for each in everything].index(log.id)]
            keys = {(exercise.exercise_id, method) for method, exercise in log.exercises}
            last_times = {key: self._last_time(earlier, *key) for key in keys}
            found[log.id] = Before(
                bests=self._bests(earlier),
                last_times={key: last for key, last in last_times.items() if last is not None},
            )
        return found

    async def last_times(
        self,
        exercises: Collection[tuple[UUID, TrainingMethod]],
        until: date,
        *,
        before: WorkoutLog | None = None,
    ) -> dict[tuple[UUID, TrainingMethod], LastTime]:
        found = {}
        for exercise_id, method in exercises:
            owner_id = self._exercises[exercise_id].owner_id
            earlier = [log for log in self._in_time(owner_id) if log.done_on <= until]
            if before is not None:
                place = until, before.created_at, before.id
                earlier = [
                    each
                    for each in earlier
                    if (each.done_on, each.created_at, each.id) < place and each.id != before.id
                ]
            last = self._last_time(earlier, exercise_id, method) or self._last_time(
                earlier, exercise_id
            )
            if last is not None:
                found[exercise_id, method] = last
        return found

    async def traces(self, owner_id: UUID) -> list[Trace]:
        logs: dict[Track, list[WorkoutLog]] = defaultdict(list)
        for log in map(self._read, self._in_time(owner_id)):
            for exercise_id, method in self._done(log):
                logs[Track(exercise_id, method, log.workout_name)].append(log)
        return [
            Trace(track, done[0].done_on, all(log.workout_id is None for log in done))
            for track, done in logs.items()
        ]

    async def lifts(self, owner_id: UUID, since: date) -> list[Lift]:
        logs = self._in_time(owner_id)
        # The best of each day, all methods included.
        strengths = defaultdict[UUID, list[tuple[date, float]]](list)
        for log in logs:
            for (exercise_id, _), sets in self._done(log).items():
                strengths[exercise_id] += [(log.done_on, estimated_strength(s)) for s in sets]
        lifts = []
        for log in logs:
            for (exercise_id, method), sets in sorted(self._done(log).items()):
                heavy = [each for each in sets if each.weight_kg is not None]
                best = max(s for day, s in strengths[exercise_id] if day <= log.done_on)
                lift = Lift(
                    track=Track(exercise_id, method, log.workout_name),
                    log_id=log.id,
                    done_on=log.done_on,
                    set_count=len(sets),
                    reps=sum(each.reps for each in sets),
                    longest=max(sets, key=lambda each: (each.reps, each.weight_kg or 0)),
                )
                if heavy:
                    lift = replace(
                        lift,
                        heaviest=max(heavy, key=lambda each: each.rank),
                        strongest=max(
                            heavy, key=lambda each: (round(estimated_strength(each), 9), each.rank)
                        ),
                        weighted_sets=len(heavy),
                        intensity=fmean(float(each.weight_kg or 0) for each in heavy) / best,
                    )
                lifts.append(lift)
        return [lift for lift in lifts if lift.done_on >= since]

    @staticmethod
    def _done(log: WorkoutLog) -> dict[tuple[UUID, LiftMethod], list[LoggedSet]]:
        done = defaultdict[tuple[UUID, LiftMethod], list[LoggedSet]](list)
        for method, exercise in log.exercises:
            for position, each in enumerate(exercise.sets, start=1):
                done[exercise.exercise_id, LiftMethod.of(method, position)].append(each)
        return done

    async def add(self, log: WorkoutLog) -> None:
        self._logs[log.id] = log

    async def update(self, log: WorkoutLog) -> None:
        self._logs[log.id] = log

    async def delete(self, log_id: UUID) -> None:
        self._logs.pop(log_id, None)

    def _in_time(self, owner_id: UUID) -> list[WorkoutLog]:
        own = [log for log in self._logs.values() if log.owner_id == owner_id]
        return sorted(own, key=lambda log: (log.done_on, log.created_at, log.id))

    def _read(self, log: WorkoutLog) -> WorkoutLog:
        workout_id = log.workout_id if log.workout_id in self._workouts else None
        return replace(log, workout_id=workout_id).naming(self._exercises)

    @staticmethod
    def _last_time(
        logs: Sequence[WorkoutLog], exercise_id: UUID, method: TrainingMethod | None = None
    ) -> LastTime | None:
        for log in reversed(logs):
            done = [
                Performance(log.done_on, each, exercise.sets)
                for each, exercise in log.exercises
                if exercise.exercise_id == exercise_id and method in (None, each)
            ]
            if done:
                # With any method, only one: the same as the real one if there are several.
                first = min(each.method for each in done)
                return LastTime(tuple(each for each in done if each.method == first))
        return None

    @staticmethod
    def _bests(logs: Sequence[WorkoutLog]) -> dict[tuple[UUID, LiftMethod], Best]:
        sets = defaultdict[tuple[UUID, LiftMethod], list[LoggedSet]](list)
        for log in logs:
            for key, done in InMemoryWorkoutLogRepository._done(log).items():
                sets[key] += done
        return {
            key: Best(
                max((e.weight_kg for e in done if e.weight_kg is not None), default=None),
                max((e.reps for e in done if e.weight_kg is None), default=None),
            )
            for key, done in sets.items()
        }


class InMemoryChartRepository(ChartRepository):
    """An exercise that is deleted leaves the charts, like in the real one."""

    def __init__(self, charts: dict[UUID, Chart], exercises: Mapping[UUID, Exercise]) -> None:
        self._charts, self._exercises = charts, exercises

    async def get(self, chart_id: UUID) -> Chart | None:
        chart = self._charts.get(chart_id)
        return None if chart is None else self._read(chart)

    async def lock(self, chart_id: UUID) -> Chart:
        if chart_id not in self._charts:
            raise NotFoundError("Chart not found")
        return self._read(self._charts[chart_id])

    async def lock_all(self, owner_id: UUID) -> list[Chart]:
        return await self.of_owner(owner_id)

    async def of_owner(self, owner_id: UUID) -> list[Chart]:
        own = (self._read(chart) for chart in self._charts.values() if chart.owner_id == owner_id)
        return sorted(own, key=lambda chart: chart.position)

    async def add(self, chart: Chart) -> None:
        self._charts[chart.id] = chart

    async def update(self, chart: Chart) -> None:
        self._charts[chart.id] = chart

    async def delete(self, chart_id: UUID) -> None:
        self._charts.pop(chart_id, None)

    def _read(self, chart: Chart) -> Chart:
        left = tuple(each for each in chart.settings.exercise_ids if each in self._exercises)
        return replace(chart, settings=replace(chart.settings, exercise_ids=left))


class InMemoryHealthEntryRepository(HealthEntryRepository):
    def __init__(self, entries: dict[UUID, HealthEntry]) -> None:
        self._entries = entries

    async def get(self, entry_id: UUID) -> HealthEntry | None:
        return self._entries.get(entry_id)

    async def lock(self, entry_id: UUID) -> HealthEntry:
        if entry_id not in self._entries:
            raise NotFoundError("Health entry not found")
        return self._entries[entry_id]

    async def page(self, owner_id: UUID, limit: int, offset: int) -> Page[HealthEntry]:
        own = [entry for entry in self._entries.values() if entry.owner_id == owner_id]
        own.sort(key=lambda entry: (entry.starts_on, entry.period), reverse=True)
        return Page(own[offset : offset + limit], len(own))

    async def of_owner(self, owner_id: UUID) -> list[HealthEntry]:
        own = (entry for entry in self._entries.values() if entry.owner_id == owner_id)
        return sorted(own, key=lambda entry: (entry.starts_on, entry.period))

    async def starting_on(
        self, owner_id: UUID, period: HealthPeriod, days: Collection[date]
    ) -> list[HealthEntry]:
        return [
            entry
            for entry in self._entries.values()
            if entry.owner_id == owner_id and entry.period is period and entry.starts_on in days
        ]

    async def add(self, entry: HealthEntry) -> None:
        if await self.starting_on(entry.owner_id, entry.period, [entry.starts_on]):
            raise HealthEntryExistsError
        self._entries[entry.id] = entry

    async def update(self, entry: HealthEntry) -> None:
        self._entries[entry.id] = entry

    async def delete(self, entry_id: UUID) -> None:
        self._entries.pop(entry_id, None)


class InMemoryHealthChartRepository(HealthChartRepository):
    def __init__(self, charts: dict[UUID, HealthChart]) -> None:
        self._charts = charts

    async def get(self, chart_id: UUID) -> HealthChart | None:
        return self._charts.get(chart_id)

    async def lock(self, chart_id: UUID) -> HealthChart:
        if chart_id not in self._charts:
            raise NotFoundError("Chart not found")
        return self._charts[chart_id]

    async def lock_all(self, owner_id: UUID) -> list[HealthChart]:
        return await self.of_owner(owner_id)

    async def of_owner(self, owner_id: UUID) -> list[HealthChart]:
        own = (chart for chart in self._charts.values() if chart.owner_id == owner_id)
        return sorted(own, key=lambda chart: chart.position)

    async def add(self, chart: HealthChart) -> None:
        self._charts[chart.id] = chart

    async def update(self, chart: HealthChart) -> None:
        self._charts[chart.id] = chart

    async def delete(self, chart_id: UUID) -> None:
        self._charts.pop(chart_id, None)


class InMemoryDietDayRepository(DietDayRepository):
    """Reads the meals and the workouts as they are now, like the real one."""

    def __init__(
        self,
        diet_days: dict[UUID, DietDay],
        meals: InMemoryMealRepository,
        workouts: InMemoryWorkoutRepository,
    ) -> None:
        self._diet_days = diet_days
        self._meals = meals
        self._workouts = workouts

    async def get(self, diet_day_id: UUID) -> DietDay | None:
        if diet_day_id not in self._diet_days:
            return None
        return await self._read(self._diet_days[diet_day_id])

    async def lock(self, diet_day_id: UUID) -> DietDay:
        if diet_day_id not in self._diet_days:
            raise NotFoundError("Diet day not found")
        return await self._read(self._diet_days[diet_day_id])

    async def lock_all(self, owner_id: UUID) -> list[DietDay]:
        return await self.of_owner(owner_id)

    async def of_owner(self, owner_id: UUID) -> list[DietDay]:
        days = [day for day in self._diet_days.values() if day.owner_id == owner_id]
        return [await self._read(day) for day in sorted(days, key=lambda day: day.position)]

    async def last_position(self, owner_id: UUID) -> int:
        return max((day.position for day in await self.of_owner(owner_id)), default=0)

    async def latest(self, limit: int, exclude_owner_id: UUID | None) -> list[DietDay]:
        days = [day for day in self._diet_days.values() if day.owner_id != exclude_owner_id]
        newest_first = sorted(days, key=lambda day: day.created_at, reverse=True)
        return [await self._read(day) for day in newest_first[:limit]]

    async def add(self, diet_day: DietDay) -> None:
        self._diet_days[diet_day.id] = diet_day

    async def update(self, diet_day: DietDay) -> None:
        self._diet_days[diet_day.id] = diet_day

    async def delete(self, diet_day_id: UUID) -> None:
        self._diet_days.pop(diet_day_id, None)

    async def _read(self, day: DietDay) -> DietDay:
        meals = {meal.id: meal for meal in await self._meals.hold([m.meal.id for m in day.meals])}
        planned = day.workout
        if planned is not None and planned.workout is not None:
            planned = DayWorkout(planned.time, await self._workouts.get(planned.workout.id))
        return replace(
            day,
            meals=in_order([DayMeal(each.time, meals[each.meal.id]) for each in day.meals]),
            workout=planned,
        )


class InMemoryEmailLinkRepository(EmailLinkRepository):
    def __init__(self, links: dict[str, EmailLink], revoked: set[str]) -> None:
        self._links, self._revoked = links, revoked

    async def add(self, link: EmailLink) -> None:
        self._links[link.token_hash] = link

    async def find_user(self, token_hash: str, purpose: LinkPurpose, now: datetime) -> UUID | None:
        link = self._links.get(token_hash)
        works = self._works(token_hash, now) and link is not None and link.purpose == purpose
        return link.user_id if works and link is not None else None

    async def revoke(self, token_hash: str, now: datetime) -> bool:
        works = self._works(token_hash, now)
        self._revoked.add(token_hash)
        return works

    async def revoke_all(
        self, user_id: UUID, purposes: Collection[LinkPurpose], now: datetime
    ) -> None:
        self._revoked |= {
            link.token_hash
            for link in self._links.values()
            if link.user_id == user_id and link.purpose in purposes
        }

    async def count_since(self, user_id: UUID, moment: datetime) -> int:
        return sum(
            link.user_id == user_id and link.created_at > moment for link in self._links.values()
        )

    async def delete_until(self, user_id: UUID, moment: datetime) -> None:
        for link in list(self._links.values()):
            if link.user_id == user_id and link.created_at <= moment:
                del self._links[link.token_hash]

    def _works(self, token_hash: str, now: datetime) -> bool:
        link = self._links.get(token_hash)
        return link is not None and token_hash not in self._revoked and link.expires_at > now


class InMemoryDailyEmailRepository(DailyEmailRepository):
    def __init__(self, days: dict[date, int]) -> None:
        self._days = days

    async def count(self, day: date) -> int:
        return self._days.get(day, 0)

    async def add_one(self, day: date, limit: int) -> bool:
        if await self.count(day) >= limit:
            return False
        self._days[day] = await self.count(day) + 1
        return True


class InMemoryFeedbackRepository(FeedbackRepository):
    def __init__(
        self,
        posts: dict[UUID, FeedbackPost],
        votes: set[tuple[UUID, UUID]],
        users: dict[UUID, User],
    ) -> None:
        self._posts, self._votes, self._users = posts, votes, users

    async def lock(self, post_id: UUID) -> FeedbackPost:
        if post_id not in self._posts:
            raise NotFoundError("Post not found")
        return self._posts[post_id]

    async def hold(self, post_ids: Collection[UUID]) -> list[FeedbackPost]:
        return [post for post in self._posts.values() if post.id in post_ids]

    async def view(self, post_id: UUID, viewer_id: UUID) -> FeedbackView | None:
        post = self._posts.get(post_id)
        return None if post is None else self._seen(post, viewer_id)

    async def page(
        self,
        viewer_id: UUID,
        chosen: FeedbackFilter,
        sort: FeedbackSort,
        limit: int,
        offset: int,
    ) -> Page[FeedbackView]:
        views = [
            self._seen(post, viewer_id)
            for post in self._posts.values()
            if chosen.category in (None, post.category)
            and chosen.status in (None, post.status)
            and chosen.author_id in (None, post.author_id)
        ]
        views.sort(key=lambda view: view.post.created_at, reverse=True)
        if sort is FeedbackSort.VOTES:
            views.sort(key=lambda view: view.votes, reverse=True)
        return Page(views[offset : offset + limit], len(views))

    async def count_by_category(self) -> Mapping[FeedbackCategory, int]:
        return {
            category: sum(post.category is category for post in self._posts.values())
            for category in FeedbackCategory
        }

    async def add(self, post: FeedbackPost) -> None:
        self._posts[post.id] = post

    async def update(self, post: FeedbackPost) -> None:
        self._posts[post.id] = post

    async def delete(self, post_id: UUID) -> None:
        self._posts.pop(post_id, None)
        self._votes -= {vote for vote in self._votes if vote[0] == post_id}

    async def delete_all(self, author_id: UUID, statuses: Collection[FeedbackStatus]) -> None:
        for post in list(self._posts.values()):
            if post.author_id == author_id and post.status in statuses:
                await self.delete(post.id)

    async def add_vote(self, post_id: UUID, user_id: UUID, now: datetime) -> None:
        self._votes.add((post_id, user_id))

    async def remove_vote(self, post_id: UUID, user_id: UUID) -> None:
        self._votes.discard((post_id, user_id))

    def _seen(self, post: FeedbackPost, viewer_id: UUID) -> FeedbackView:
        return FeedbackView(
            post=post,
            author=None if post.author_id is None else self._users[post.author_id],
            votes=sum(post_id == post.id for post_id, _ in self._votes),
            voted=(post.id, viewer_id) in self._votes,
        )


class InMemoryUnitOfWork(UnitOfWork):
    """Forgets everything that is not committed."""

    def __init__(self) -> None:
        self.saved_users: dict[UUID, User] = {}
        self.saved_tokens: dict[str, RefreshToken] = {}
        self.saved_supplements: dict[UUID, Supplement] = {}
        self.saved_restocks: dict[UUID, Restock] = {}
        self.saved_restock_calendars: dict[UUID, RestockCalendar] = {}
        self.saved_notifications: dict[UUID, Notification] = {}
        self.saved_foods: dict[UUID, Food] = {}
        self.saved_meals: dict[UUID, Meal] = {}
        self.saved_exercises: dict[UUID, Exercise] = {}
        self.saved_workouts: dict[UUID, Workout] = {}
        self.saved_workout_logs: dict[UUID, WorkoutLog] = {}
        self.saved_charts: dict[UUID, Chart] = {}
        self.saved_diet_days: dict[UUID, DietDay] = {}
        self.saved_links: dict[str, EmailLink] = {}
        self.saved_revoked_links: set[str] = set()
        self.saved_daily_emails: dict[date, int] = {}
        self.saved_posts: dict[UUID, FeedbackPost] = {}
        self.saved_health_entries: dict[UUID, HealthEntry] = {}
        self.saved_health_charts: dict[UUID, HealthChart] = {}
        # The post, then the voter.
        self.saved_votes: set[tuple[UUID, UUID]] = set()

    async def __aenter__(self) -> Self:
        self._users, self._tokens = dict(self.saved_users), dict(self.saved_tokens)
        self._posts, self._votes = dict(self.saved_posts), set(self.saved_votes)
        self.feedback = InMemoryFeedbackRepository(self._posts, self._votes, self._users)
        self._supplements = dict(self.saved_supplements)
        self._restocks = dict(self.saved_restocks)
        self._restock_calendars = dict(self.saved_restock_calendars)
        self._notifications = dict(self.saved_notifications)
        self._foods = dict(self.saved_foods)
        self._meals, self._diet_days = dict(self.saved_meals), dict(self.saved_diet_days)
        self.users = InMemoryUserRepository(
            self._users,
            self._supplements,
            self._meals,
            self._diet_days,
            self._posts,
            self._votes,
        )
        self.refresh_tokens = InMemoryRefreshTokenRepository(self._tokens)
        self.supplements = InMemorySupplementRepository(
            self._supplements, self._users, self._restocks, self._notifications, self._meals
        )
        self.restocks = InMemoryRestockRepository(self._restocks, self._supplements)
        self.restock_calendars = InMemoryRestockCalendarRepository(self._restock_calendars)
        self.notifications = InMemoryNotificationRepository(self._notifications)
        self.foods = InMemoryFoodRepository(self._foods, self._meals)
        meals = InMemoryMealRepository(self._meals, self._foods, self._supplements, self._diet_days)
        self.meals = meals
        self._exercises, self._workouts = dict(self.saved_exercises), dict(self.saved_workouts)
        self._workout_logs = dict(self.saved_workout_logs)
        self.exercises = InMemoryExerciseRepository(
            self._exercises, self._workouts, self._workout_logs
        )
        workouts = InMemoryWorkoutRepository(self._workouts, self._exercises)
        self.workouts = workouts
        self.workout_logs = InMemoryWorkoutLogRepository(
            self._workout_logs, self._exercises, self._workouts
        )
        self._charts = dict(self.saved_charts)
        self.charts = InMemoryChartRepository(self._charts, self._exercises)
        self.diet_days = InMemoryDietDayRepository(self._diet_days, meals, workouts)
        self._links, self._revoked = dict(self.saved_links), set(self.saved_revoked_links)
        self.email_links = InMemoryEmailLinkRepository(self._links, self._revoked)
        self._health_entries = dict(self.saved_health_entries)
        self.health_entries = InMemoryHealthEntryRepository(self._health_entries)
        self._health_charts = dict(self.saved_health_charts)
        self.health_charts = InMemoryHealthChartRepository(self._health_charts)
        self._daily_emails = dict(self.saved_daily_emails)
        self.daily_emails = InMemoryDailyEmailRepository(self._daily_emails)
        return self

    async def __aexit__(self, *error: object) -> None: ...

    async def snapshot(self) -> None: ...  # `__aenter__` copies everything already.

    async def commit(self) -> None:
        self.saved_users, self.saved_tokens = self._users, self._tokens
        self.saved_supplements = self._supplements
        self.saved_restocks = self._restocks
        self.saved_restock_calendars = self._restock_calendars
        self.saved_notifications = self._notifications
        self.saved_foods = self._foods
        self.saved_meals, self.saved_diet_days = self._meals, self._diet_days
        self.saved_exercises, self.saved_workouts = self._exercises, self._workouts
        self.saved_workout_logs, self.saved_charts = self._workout_logs, self._charts
        self.saved_links, self.saved_revoked_links = self._links, self._revoked
        self.saved_daily_emails = self._daily_emails
        self.saved_health_entries = self._health_entries
        self.saved_health_charts = self._health_charts
        self.saved_posts, self.saved_votes = self._posts, self._votes
