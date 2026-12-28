"""Rules on validated workouts: what can be written, who sees it, and what it is compared with."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from src.domain.exceptions import (
    DomainError,
    EmptyWorkoutLogError,
    ForbiddenError,
    FutureWorkoutError,
    InvalidInputError,
    InvalidTaskError,
    NotFoundError,
)
from src.domain.model.exercise import Exercise, LoggedSet, Muscle
from src.domain.model.user import User
from src.domain.model.workout import TrainingMethod, Workout
from src.domain.model.workout_log import (
    LiftMethod,
    LoggedExercise,
    LoggedTask,
    ReviewedLog,
    WorkoutLog,
)
from src.domain.services.exercises import ExerciseService
from src.domain.services.workout_logs import WorkoutLogService
from src.domain.services.workouts import WorkoutService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, CREATED, a_task, done, sets

CLASSIC, TOP_SET, DROP_SET, BI_SET, SUPERSET, CIRCUIT = TrainingMethod
TODAY = date(2027, 1, 15)
type Sets = tuple[LoggedSet, ...]


def an_exercise(name: str, muscle: Muscle | None = None, owner: User = ALICE) -> Exercise:
    return Exercise(uuid4(), owner.id, name, CREATED, CREATED, muscle)


BENCH, SQUAT = an_exercise("Bench", Muscle.CHEST), an_exercise("Squat", Muscle.QUADS)
DIPS, CURL = an_exercise("Dips", Muscle.CHEST), an_exercise("Curl")
OF_BOB = an_exercise("Bench", owner=BOB)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def work(clock: FakeClock) -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    work.saved_exercises = {each.id: each for each in (BENCH, SQUAT, DIPS, CURL, OF_BOB)}
    return work


@pytest.fixture
def workouts(work: InMemoryUnitOfWork, clock: FakeClock) -> WorkoutService:
    return WorkoutService(lambda: work, clock)


@pytest.fixture
def logs(work: InMemoryUnitOfWork, clock: FakeClock) -> WorkoutLogService:
    return WorkoutLogService(lambda: work, clock)


@pytest.fixture
async def push(workouts: WorkoutService) -> Workout:
    """The program: bench, then dips and curls."""
    tasks = (
        a_task(TOP_SET, ("Bench", sets((100, 5), (80, 8), (80, 8)))),
        a_task(SUPERSET, ("Dips", sets((None, 10))), ("Curl", sets((12, 10))), rounds=3, rest=60),
    )
    return await workouts.create(ALICE, name="Push", tasks=tasks)


def did(method: TrainingMethod, *exercises: tuple[Exercise, Sets]) -> LoggedTask:
    return LoggedTask(
        method,
        tuple(LoggedExercise(each.id, what, each.name, each.muscle) for each, what in exercises),
    )


def bench(*each: tuple[float | None, int], method: TrainingMethod = CLASSIC) -> LoggedTask:
    return did(method, (BENCH, done(*each)))


async def test_validating_a_workout(
    logs: WorkoutLogService,
    workouts: WorkoutService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    push: Workout,
) -> None:
    # A set less, one more, and no curl.
    tasks = (
        bench((102.5, 4), (80, 8), method=TOP_SET),
        did(SUPERSET, (DIPS, done(*[(None, 9)] * 4))),
    )

    reviewed = await logs.create(ALICE, push.id, done_on=TODAY, tasks=tasks)

    assert reviewed.log == WorkoutLog(
        id=reviewed.log.id,
        owner_id=ALICE.id,
        workout_id=push.id,
        workout_name="Push",
        done_on=TODAY,
        tasks=tasks,
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert await logs.get(ALICE, reviewed.log.id) == reviewed
    # The program says what to do, whatever was done.
    assert await workouts.get(push.id) == push
    assert (reviewed.set_count, reviewed.sets_by_muscle) == (6, [(Muscle.CHEST, 6)])


async def test_a_validated_workout_outlives_its_workout(
    logs: WorkoutLogService, workouts: WorkoutService, push: Workout
) -> None:
    first = await logs.create(ALICE, push.id, done_on=TODAY, tasks=(bench((100, 5)),))

    # Neither the program nor its name rewrites what was done.
    await workouts.update(ALICE, push.id, name="Chest", tasks=push.tasks[1:])
    second = await logs.create(ALICE, push.id, done_on=TODAY, tasks=(bench((100, 5)),))
    assert (await logs.get(ALICE, first.log.id)).log == first.log
    assert second.log.workout_name == "Chest"

    await workouts.delete(ALICE, push.id)
    assert (await logs.get(ALICE, first.log.id)).log == replace(first.log, workout_id=None)


async def test_what_an_exercise_is_called_now(
    logs: WorkoutLogService, work: InMemoryUnitOfWork, clock: FakeClock, push: Workout
) -> None:
    log_id = (await logs.create(ALICE, push.id, done_on=TODAY, tasks=(bench((100, 5)),))).log.id

    exercises = ExerciseService(lambda: work, clock)
    await exercises.update(ALICE, BENCH.id, name="Bench press", muscle=Muscle.TRICEPS)

    reviewed = await logs.get(ALICE, log_id)
    [(_, exercise)] = reviewed.log.exercises
    assert (exercise.name, exercise.muscle) == ("Bench press", Muscle.TRICEPS)
    assert reviewed.sets_by_muscle == [(Muscle.TRICEPS, 1)]


@pytest.mark.parametrize(
    "task",
    [
        bench((None, 1)),
        bench((0.001, 1000)),
        bench(*[(100, 5)] * 50),
        # Half of what the method is made of was skipped.
        *(bench((100, 5), method=method) for method in TrainingMethod),
        *(
            did(method, (BENCH, done((100, 5))), (DIPS, done((None, 5))))
            for method in (BI_SET, SUPERSET)
        ),
        # The rounds do not have to be complete.
        did(CIRCUIT, (BENCH, done((100, 5), (100, 4))), (DIPS, done((None, 5)))),
        did(CIRCUIT, *[(DIPS, done((None, 5)))] * 20),
    ],
)
async def test_what_can_be_validated(
    logs: WorkoutLogService, push: Workout, task: LoggedTask
) -> None:
    reviewed = await logs.create(ALICE, push.id, done_on=TODAY, tasks=(task,))

    assert reviewed.log.tasks == (task,)


@pytest.mark.parametrize(
    ("task", "reason"),
    [
        (LoggedTask(CLASSIC, ()), "number of exercises must be 1"),
        (
            did(CLASSIC, (BENCH, done((1, 1))), (DIPS, done((1, 1)))),
            "number of exercises must be 1",
        ),
        (did(BI_SET, *[(DIPS, done((1, 1)))] * 3), "number of exercises must be from 1 to 2"),
        (did(CIRCUIT, *[(DIPS, done((1, 1)))] * 21), "number of exercises must be from 1 to 20"),
        (bench(), "number of sets of each exercise must be from 1 to 50"),
        (bench(*[(100, 5)] * 51), "number of sets of each exercise must be from 1 to 50"),
        *((bench((100, reps)), "number of repetitions") for reps in (0, -1, 1001)),
        *((bench((weight, 5)), "weight must be more than 0") for weight in (0, -1, 0.0001, 1e9)),
    ],
)
async def test_what_cannot_be_validated(
    logs: WorkoutLogService,
    work: InMemoryUnitOfWork,
    push: Workout,
    task: LoggedTask,
    reason: str,
) -> None:
    valid = bench((100, 5))
    # The message names the right one.
    with pytest.raises(InvalidTaskError, match=rf"^Task 2\. .*{reason}"):
        await logs.create(ALICE, push.id, done_on=TODAY, tasks=(valid, task))
    assert work.saved_workout_logs == {}

    saved = (await logs.create(ALICE, push.id, done_on=TODAY, tasks=(valid,))).log
    with pytest.raises(InvalidTaskError, match=r"^Task 1\."):
        await logs.update(ALICE, saved.id, tasks=(task,))
    assert (await logs.get(ALICE, saved.id)).log == saved


@pytest.mark.parametrize(
    ("done_on", "tasks", "error"),
    [
        (TODAY + timedelta(days=1), (bench((100, 5)),), FutureWorkoutError),
        (date(1999, 12, 31), (bench((100, 5)),), InvalidInputError),
        (date(27, 1, 15), (bench((100, 5)),), InvalidInputError),
        (TODAY, (), EmptyWorkoutLogError),
        (TODAY, (bench((100, 5)),) * 51, InvalidInputError),
        (TODAY, (did(CLASSIC, (OF_BOB, done((100, 5)))),), InvalidInputError),
        (TODAY, (did(CLASSIC, (an_exercise("Unknown"), done((100, 5)))),), InvalidInputError),
    ],
)
async def test_the_day_the_tasks_and_the_exercises(
    logs: WorkoutLogService,
    work: InMemoryUnitOfWork,
    push: Workout,
    done_on: date,
    tasks: tuple[LoggedTask, ...],
    error: type[DomainError],
) -> None:
    with pytest.raises(error) as refused:
        await logs.create(ALICE, push.id, done_on=done_on, tasks=tasks)
    assert refused.type is error
    assert work.saved_workout_logs == {}

    saved = (await logs.create(ALICE, push.id, done_on=TODAY, tasks=(bench((100, 5)),))).log
    with pytest.raises(error):
        await logs.update(ALICE, saved.id, done_on=done_on, tasks=tasks)
    assert (await logs.get(ALICE, saved.id)).log == saved


async def test_the_day_changes_at_midnight_in_france(
    logs: WorkoutLogService, clock: FakeClock, push: Workout
) -> None:
    # 23:30 on January 15 in UTC, half past midnight in Paris.
    clock.advance(timedelta(hours=11, minutes=30))

    log = (
        await logs.create(
            ALICE, push.id, done_on=TODAY + timedelta(days=1), tasks=(bench((100, 5)),)
        )
    ).log

    assert log.done_on == date(2027, 1, 16)


async def test_correcting_and_deleting(
    logs: WorkoutLogService, work: InMemoryUnitOfWork, clock: FakeClock, push: Workout
) -> None:
    saved = (await logs.create(ALICE, push.id, done_on=TODAY, tasks=(bench((100, 5)),))).log
    clock.advance(timedelta(minutes=1))

    moved = (await logs.update(ALICE, saved.id, done_on=date(2027, 1, 10))).log
    corrected = (await logs.update(ALICE, saved.id, tasks=(bench((90, 5)), bench((80, 8))))).log

    assert moved == replace(saved, done_on=date(2027, 1, 10), updated_at=clock.now())
    assert corrected == replace(moved, tasks=(bench((90, 5)), bench((80, 8))))
    await logs.delete(ALICE, saved.id)
    assert work.saved_workout_logs == {}


async def test_an_exercise_that_left_the_list_can_still_be_corrected(
    logs: WorkoutLogService,
    workouts: WorkoutService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    push: Workout,
) -> None:
    saved = (await logs.create(ALICE, push.id, done_on=TODAY, tasks=(bench((100, 5)),))).log
    await workouts.delete(ALICE, push.id)
    await ExerciseService(lambda: work, clock).delete(ALICE, BENCH.id)
    assert work.saved_exercises[BENCH.id].hidden

    corrected = await logs.update(ALICE, saved.id, tasks=(bench((90, 5)),))

    assert corrected.log.tasks == (bench((90, 5)),)


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_they_are_private(
    logs: WorkoutLogService, work: InMemoryUnitOfWork, push: Workout, stranger: User
) -> None:
    saved = (await logs.create(ALICE, push.id, done_on=TODAY, tasks=(bench((100, 5)),))).log

    for log_id in (saved.id, uuid4()):
        for attempt in (
            logs.get(stranger, log_id),
            logs.last_performances_before(stranger, log_id),
            logs.update(stranger, log_id, done_on=date(2027, 1, 1)),
            logs.delete(stranger, log_id),
        ):
            # The same answer as for one that does not exist.
            with pytest.raises(NotFoundError, match="Validated workout not found"):
                await attempt
    # A workout is public: saying that it exists tells nothing.
    with pytest.raises(ForbiddenError):
        await logs.create(stranger, push.id, done_on=TODAY, tasks=(bench((100, 5)),))
    with pytest.raises(ForbiddenError):
        await logs.last_performances(stranger, push.id)
    page, names = await logs.page(stranger, 20, 0)
    assert (page.items, page.total, names) == ([], 0, [])
    assert [*work.saved_workout_logs.values()] == [saved]


async def test_what_does_not_exist(logs: WorkoutLogService, work: InMemoryUnitOfWork) -> None:
    with pytest.raises(NotFoundError, match="Workout not found"):
        await logs.create(ALICE, uuid4(), done_on=TODAY, tasks=(bench((100, 5)),))
    with pytest.raises(NotFoundError, match="Workout not found"):
        await logs.last_performances(ALICE, uuid4())
    del work.saved_users[ALICE.id]
    with pytest.raises(NotFoundError, match="User not found"):
        await logs.create(ALICE, uuid4(), done_on=TODAY, tasks=(bench((100, 5)),))


async def test_the_history(
    logs: WorkoutLogService, workouts: WorkoutService, clock: FakeClock, push: Workout
) -> None:
    legs = await workouts.create(ALICE, name="Legs", tasks=push.tasks)
    ids = []
    # The second and the third one are on the same day.
    for workout, day in ((push, 3), (legs, 5), (push, 5), (push, 1)):
        clock.advance(timedelta(minutes=1))
        log = await logs.create(
            ALICE, workout.id, done_on=date(2027, 1, day), tasks=(bench((100, 5)),)
        )
        ids.append(log.log.id)
    first, second, third, oldest = ids

    async def found(limit: int = 20, offset: int = 0, **only: object) -> tuple[list[UUID], int]:
        page, names = await logs.page(ALICE, limit, offset, **only)  # type: ignore[arg-type]
        assert names == ["Legs", "Push"]
        return [each.log.id for each in page.items], page.total

    assert await found() == ([third, second, first, oldest], 4)
    assert await found(limit=2, offset=1) == ([second, first], 4)
    assert await found(workout_id=push.id, limit=1) == ([third], 3)
    assert await found(workout_name="Legs") == ([second], 1)
    assert await found(workout_name="legs") == ([], 0)


class History:
    """Validates one workout a day, each with a few sets."""

    def __init__(self, logs: WorkoutLogService, workout: Workout) -> None:
        self._logs, self._workout = logs, workout
        self._day = date(2027, 1, 1)

    async def add(self, *tasks: LoggedTask) -> ReviewedLog:
        self._day += timedelta(days=1)
        return await self._logs.create(ALICE, self._workout.id, done_on=self._day, tasks=tasks)


@pytest.fixture
def history(logs: WorkoutLogService, push: Workout) -> History:
    return History(logs, push)


def records(reviewed: ReviewedLog) -> list[tuple[str, LiftMethod, Decimal | None, int]]:
    return [
        (each.name, each.method, each.best.weight_kg, each.best.reps) for each in reviewed.records
    ]


async def test_a_record_is_heavier_than_everything_before(history: History) -> None:
    # Nothing to beat yet.
    assert records(await history.add(bench((80, 8), (90, 5)))) == []
    # As heavy, and longer: better than the last time, but not a record.
    longer = await history.add(bench((90, 6)))
    assert (records(longer), longer.improved) == ([], 1)

    beaten = await history.add(bench((85, 8), (95, 3), (92.5, 5), (95, 4), (95, 4)))

    # One for the exercise, on its best set. Of two that are the same, the first one.
    assert records(beaten) == [("Bench", LiftMethod.CLASSIC, Decimal(95), 4)]
    assert [each.place for each in beaten.records] == [(0, 0, 3)]
    lighter = await history.add(bench((94, 10)))
    assert (records(lighter), lighter.improved) == ([], 0)
    # Better than the last time, but not than ever.
    again = await history.add(bench((95, 4)))
    assert (records(again), again.improved) == ([], 1)


async def test_each_method_has_its_own_records(history: History) -> None:
    """100 kg on five repetitions, then 80 kg on eight: neither says anything of the other."""
    await history.add(bench((100, 5), (80, 8), (80, 8), method=TOP_SET))

    back_off = await history.add(bench((100, 6), (80, 7), (82.5, 8), method=TOP_SET))
    assert records(back_off) == [("Bench", LiftMethod.BACK_OFF, Decimal("82.5"), 8)]
    # The best set of the exercise is the top set.
    assert back_off.improved == 1

    # The first time with this method.
    classic = await history.add(bench((120, 1)))
    assert (records(classic), classic.improved, classic.previous) == ([], 0, [None])

    both = await history.add(
        bench((105, 5), (85, 8), method=TOP_SET),
        did(SUPERSET, (DIPS, done((None, 5))), (CURL, done((10, 5)))),
        bench((121, 1)),
    )
    assert records(both) == [
        ("Bench", LiftMethod.TOP_SET, Decimal(105), 5),
        ("Bench", LiftMethod.BACK_OFF, Decimal(85), 8),
        ("Bench", LiftMethod.CLASSIC, Decimal(121), 1),
    ]
    assert both.improved == 1


async def test_a_record_at_bodyweight(history: History) -> None:
    def dips(*each: tuple[float | None, int]) -> LoggedTask:
        return did(CLASSIC, (DIPS, done(*each)))

    await history.add(dips((None, 10)))
    assert records(await history.add(dips((None, 10)))) == []
    assert records(await history.add(dips((None, 9), (None, 12)))) == [
        ("Dips", LiftMethod.CLASSIC, None, 12)
    ]
    # The first weight beats every set without any.
    assert records(await history.add(dips((None, 15), (5, 3)))) == [
        ("Dips", LiftMethod.CLASSIC, Decimal(5), 3)
    ]
    # From then on, only the weight counts.
    assert records(await history.add(dips((None, 30)))) == []


async def test_correcting_the_past_changes_the_records_that_follow(
    logs: WorkoutLogService, history: History
) -> None:
    first = await history.add(bench((90, 5)))
    second = await history.add(bench((95, 5)))
    assert len(second.records) == 1

    await logs.update(ALICE, first.log.id, tasks=(bench((95, 5)),))
    after = await logs.get(ALICE, second.log.id)
    assert (after.records, after.improved) == ([], 0)
    # Seen from the past, the future does not exist.
    corrected = await logs.update(ALICE, first.log.id, done_on=TODAY)
    assert (corrected.records, corrected.improved) == ([], 0)
    before = await logs.get(ALICE, second.log.id)
    assert (before.records, before.previous) == ([], [None])

    await logs.delete(ALICE, second.log.id)
    assert (await logs.get(ALICE, first.log.id)).previous == [None]


async def test_what_came_before_each_exercise(history: History) -> None:
    await history.add(bench((60, 10)), did(SUPERSET, (DIPS, done((None, 5)))))
    heavy, light = bench((100, 5)), bench((70, 12))
    await history.add(heavy, light)
    # Another method in between.
    await history.add(bench((80, 5), (60, 5), method=DROP_SET))

    reviewed = await history.add(
        heavy, bench((71, 12)), light, did(SUPERSET, (DIPS, done((None, 5))))
    )

    third_day = date(2027, 1, 3)
    # Heavy with heavy, light with light, and the last one again if there is one more.
    assert [each and (each.done_on, each.sets) for each in reviewed.previous] == [
        (third_day, done((100, 5))),
        (third_day, done((70, 12))),
        (third_day, done((70, 12))),
        (date(2027, 1, 2), done((None, 5))),
    ]
    # The best of the bench was 100 kg on both days.
    assert reviewed.improved == 0
    # Whatever the order they were done in.
    await history.add(light, heavy)
    assert (await history.add(bench((90, 5)))).improved == 0
    assert (await history.add(bench((91, 5)))).improved == 1


async def test_what_to_start_from(
    logs: WorkoutLogService,
    workouts: WorkoutService,
    history: History,
    push: Workout,
    clock: FakeClock,
) -> None:
    async def last(until: date | None = None) -> list[tuple[date, TrainingMethod, Sets] | None]:
        workout, performances = await logs.last_performances(ALICE, push.id, until)
        assert workout == push
        return [
            None if each is None else (each.done_on, each.method, each.sets)
            for each in performances
        ]

    second, third = date(2027, 1, 2), date(2027, 1, 3)
    # The bench of the workout is a top set, then come the dips and the curls in a superset.
    assert await last() == [None, None, None]

    await history.add(bench((100, 5), (80, 8), method=TOP_SET), did(CLASSIC, (CURL, done((10, 8)))))
    await history.add(bench((90, 8)), did(CLASSIC, (CURL, done((11, 8)))))
    # The same method first, even if another one is more recent.
    assert await last() == [
        (second, TOP_SET, done((100, 5), (80, 8))),
        None,
        (third, CLASSIC, done((11, 8))),
    ]
    assert await last(until=second) == [
        (second, TOP_SET, done((100, 5), (80, 8))),
        None,
        (second, CLASSIC, done((10, 8))),
    ]
    assert await last(until=date(2027, 1, 1)) == [None, None, None]

    # In another workout, and on the same day: the last one that was saved.
    legs = await workouts.create(ALICE, name="Legs", tasks=push.tasks)
    for weight in (20, 15):
        clock.advance(timedelta(minutes=1))
        curls = did(SUPERSET, (CURL, done((weight, 8))))
        await logs.create(ALICE, legs.id, done_on=third, tasks=(curls,))
    assert (await last())[2] == (third, SUPERSET, done((15, 8)))


async def test_what_to_compare_with_when_correcting(
    logs: WorkoutLogService, workouts: WorkoutService, push: Workout, clock: FakeClock
) -> None:
    async def add(day: int, *tasks: LoggedTask) -> UUID:
        clock.advance(timedelta(minutes=1))
        on = date(2027, 1, day)
        return (await logs.create(ALICE, push.id, done_on=on, tasks=tasks)).log.id

    async def last(log_id: UUID, day: int | None = None) -> list[tuple[int, Sets] | None]:
        until = None if day is None else date(2027, 1, day)
        log, performances = await logs.last_performances_before(ALICE, log_id, until)
        assert log.id == log_id
        return [None if each is None else (each.done_on.day, each.sets) for each in performances]

    curls = did(CLASSIC, (CURL, done((10, 8))))
    first = await add(5, bench((60, 5)), curls)
    second = await add(5, bench((62, 5)))
    third = await add(5, bench((64, 5)), did(SUPERSET, (CURL, done((12, 8)))))
    await add(8, bench((70, 5)))

    # Never itself, nor what was saved after it on the same day.
    assert await last(first) == [None, None]
    assert await last(second) == [(5, done((60, 5)))]
    # With another method when it is the first time with this one.
    assert await last(third) == [(5, done((62, 5))), (5, done((10, 8)))]
    # On another day, before saving it: what the correction would then compare with.
    assert await last(second, 4) == [None]
    assert await last(first, 9) == [(8, done((70, 5))), (5, done((12, 8)))]
    moved = await logs.update(ALICE, first, done_on=date(2027, 1, 9))
    assert moved.previous[0] is not None
    assert moved.previous[0].sets == done((70, 5))
    # The workout can be gone.
    await workouts.delete(ALICE, push.id)
    assert await last(second) == [None]


async def test_the_sets_of_each_muscle(history: History) -> None:
    reviewed = await history.add(
        # Four lines of a drop set are four sets, whatever the weight.
        bench((40, 8), (30, 8), (20, 8), (10, 8), method=DROP_SET),
        did(
            CIRCUIT, (SQUAT, done((60, 5), (60, 5))), (DIPS, done((None, 5))), (CURL, done((9, 5)))
        ),
        did(CLASSIC, (SQUAT, done((60, 5), (60, 5), (60, 5)))),
    )

    # In the order of the muscles when they are equal. The curls have no muscle yet.
    assert reviewed.sets_by_muscle == [(Muscle.CHEST, 5), (Muscle.QUADS, 5)]
    assert reviewed.set_count == 11
