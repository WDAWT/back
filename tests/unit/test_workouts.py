"""Rules on workouts: what each training method is made of, and who changes them."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.domain.exceptions import (
    EmptyWorkoutError,
    ForbiddenError,
    InvalidInputError,
    InvalidTaskError,
    NotFoundError,
)
from src.domain.model.user import User
from src.domain.model.workout import (
    PlannedSet,
    TrainingMethod,
    Workout,
    WorkoutChanges,
    WorkoutTask,
)
from src.domain.services.workouts import WorkoutService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, SQUATS, a_task, a_workout, sets

CLASSIC, TOP_SET, DROP_SET, BI_SET, SUPERSET, CIRCUIT = TrainingMethod
GROUPS = [method for method in TrainingMethod if method.is_group]
ONE_BY_ONE = [method for method in TrainingMethod if not method.is_group]

# The program that the maintainer approved with the mockup.
BENCH = a_task(TOP_SET, ("Développé couché", sets((60, 5, 180), *[(50, 8, 120)] * 3)))
PRESS = a_task(CLASSIC, ("Développé militaire", sets(*[(30, 10, 90)] * 4)))
RAISES = a_task(
    BI_SET,
    ("Élévations latérales", sets((8, 15))),
    ("Élévations frontales", sets((6, 12))),
    rounds=3,
    rest=90,
)
TRICEPS = a_task(DROP_SET, ("Extensions triceps", sets((25, 10, 0), (20, 10, 0), (15, 10, 90))))
FINISHER = a_task(
    CIRCUIT,
    ("Pompes", sets((None, 15))),
    ("Dips", sets((None, 10))),
    ("Gainage", sets((None, 1))),
    rounds=3,
    rest=60,
)
PUSH = BENCH, PRESS, RAISES, TRICEPS, FINISHER


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def workouts(work: InMemoryUnitOfWork, clock: FakeClock) -> WorkoutService:
    return WorkoutService(lambda: work, clock)


def of_method(method: TrainingMethod, exercises: int = 0, each: int = 0) -> WorkoutTask:
    """With the least that this method needs, unless told otherwise."""
    group = method.is_group
    exercises = exercises or (2 if group else 1)
    each = each or (1 if group else 2)
    return a_task(
        method,
        *((f"Exercise {n}", sets(*[(20, 10)] * each)) for n in range(exercises)),
        rounds=3 if group else None,
        rest=60 if group else None,
    )


def with_set(changed: PlannedSet, method: TrainingMethod = CLASSIC) -> WorkoutTask:
    task = of_method(method)
    first, *others = task.exercises
    return replace(task, exercises=(replace(first, sets=(changed, *first.sets[1:])), *others))


def as_sent(workout: Workout) -> tuple[WorkoutTask, ...]:
    """Without the ids of the exercises, which `test_exercises` checks."""
    return tuple(
        replace(task, exercises=tuple(replace(each, exercise_id=None) for each in task.exercises))
        for task in workout.tasks
    )


async def test_a_workout_mixes_the_methods(workouts: WorkoutService, clock: FakeClock) -> None:
    workout = await workouts.create(ALICE, name=" Push ", description=" Monday\n", tasks=PUSH)

    assert workout == Workout(
        id=workout.id,
        owner_id=ALICE.id,
        name="Push",
        description="Monday",
        tasks=workout.tasks,
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert as_sent(workout) == PUSH
    assert await workouts.get(workout.id) == workout


def test_the_methods_that_group_several_exercises() -> None:
    assert GROUPS == [BI_SET, SUPERSET, CIRCUIT]


@pytest.mark.parametrize(
    "task",
    [
        of_method(CLASSIC, each=1),
        of_method(CLASSIC, each=50),
        *(of_method(method, each=number) for method in (TOP_SET, DROP_SET) for number in (2, 50)),
        of_method(BI_SET),
        of_method(SUPERSET),
        of_method(CIRCUIT, exercises=2),
        of_method(CIRCUIT, exercises=20),
        *(
            replace(of_method(method), rounds=rounds, rest_seconds=rest)
            for method in GROUPS
            for rounds, rest in ((1, 0), (50, 3600))
        ),
        with_set(PlannedSet(1)),
        with_set(PlannedSet(1000, Decimal("0.001"), 0)),
        with_set(PlannedSet(10, Decimal("22.5"), 3600)),
        with_set(PlannedSet(8, reps_max=12)),
        with_set(PlannedSet(1, reps_max=1000), CIRCUIT),
        # The front end warns, and the owner decides.
        a_task(DROP_SET, ("Curl", sets((10, 10), (10, 10), (12, 10)))),
        a_task(TOP_SET, ("Squat", sets((60, 5), (80, 8)))),
    ],
)
async def test_what_a_task_can_be_made_of(workouts: WorkoutService, task: WorkoutTask) -> None:
    workout = await workouts.create(ALICE, name="Legs", tasks=(task,))

    assert as_sent(workout) == (task,)


@pytest.mark.parametrize(
    ("task", "reason"),
    [
        *(
            (of_method(method, exercises=number), "number of exercises must be 1")
            for method in ONE_BY_ONE
            for number in (2, 3)
        ),
        *(
            (of_method(method, exercises=number), "number of exercises must be 2")
            for method in (BI_SET, SUPERSET)
            for number in (1, 3)
        ),
        *(
            (of_method(CIRCUIT, exercises=number), "number of exercises must be from 2 to 20")
            for number in (1, 21)
        ),
        *((replace(of_method(method), exercises=()), "exercises") for method in TrainingMethod),
        (of_method(CLASSIC, each=51), "number of sets of each exercise must be from 1 to 50"),
        *(
            (of_method(method, each=number), "number of sets of each exercise must be from 2 to 50")
            for method in (TOP_SET, DROP_SET)
            for number in (1, 51)
        ),
        *(
            (of_method(method, each=2), "number of sets of each exercise must be 1")
            for method in GROUPS
        ),
        *((a_task(method, ("Squat", ())), "number of sets") for method in ONE_BY_ONE),
        (
            a_task(CIRCUIT, ("Dips", sets((None, 10))), ("Curl", ()), rounds=3, rest=60),
            "number of sets",
        ),
        *(
            (replace(of_method(method), rounds=rounds), "number of rounds must be from 1 to 50")
            for method in GROUPS
            for rounds in (None, 0, 51)
        ),
        *(
            (replace(of_method(method), rest_seconds=rest), "rest, in seconds, must be from 0")
            for method in GROUPS
            for rest in (None, -1, 3601)
        ),
        *((replace(of_method(method), rounds=1), "there are no rounds") for method in ONE_BY_ONE),
        *((replace(of_method(method), rest_seconds=1), "after each set") for method in ONE_BY_ONE),
        *((with_set(PlannedSet(10, None, 0), method), "after the round") for method in GROUPS),
        *(
            (with_set(PlannedSet(8, reps_max=most)), "A range of repetitions goes up")
            for most in (8, 7, 0, 1001)
        ),
        *((with_set(PlannedSet(reps)), "repetitions must be from 1") for reps in (0, -1, 1001)),
        *(
            (with_set(PlannedSet(10, Decimal(weight))), "weight must be more than 0")
            for weight in ("0", "-5", "0.0001", "10000000")
        ),
        *((with_set(PlannedSet(10, None, rest)), "rest, in seconds") for rest in (-1, 3601)),
        *(
            (a_task(CLASSIC, (name, sets((20, 10)))), "name of an exercise")
            for name in ("", " \n", "x" * 101)
        ),
    ],
)
async def test_what_a_task_cannot_be_made_of(
    workouts: WorkoutService, work: InMemoryUnitOfWork, task: WorkoutTask, reason: str
) -> None:
    # The message names the right one.
    with pytest.raises(InvalidTaskError, match=rf"^Task 2\. .*{reason}"):
        await workouts.create(ALICE, name="Legs", tasks=(SQUATS, task))
    assert work.saved_workouts == {}

    workout = await workouts.create(ALICE, name="Legs", tasks=PUSH)
    with pytest.raises(InvalidTaskError, match=r"^Task 1\."):
        await workouts.update(ALICE, workout.id, tasks=(task, SQUATS))
    assert work.saved_workouts == {workout.id: workout}


async def test_the_number_of_tasks(workouts: WorkoutService, work: InMemoryUnitOfWork) -> None:
    longest = await workouts.create(ALICE, name="Legs", tasks=(SQUATS,) * 50)

    for tasks, error, message in (
        ((), EmptyWorkoutError, "at least one task"),
        ((SQUATS,) * 51, InvalidInputError, "at most 50 tasks"),
    ):
        with pytest.raises(error, match=message):
            await workouts.create(ALICE, name="Legs", tasks=tasks)
        with pytest.raises(error, match=message):
            await workouts.update(ALICE, longest.id, tasks=tasks)

    assert work.saved_workouts == {longest.id: longest}


@pytest.mark.parametrize(
    "changes", [{"name": ""}, {"name": "x" * 101}, {"description": "x" * 2001}]
)
async def test_refused_texts(workouts: WorkoutService, changes: WorkoutChanges) -> None:
    workout = await workouts.create(ALICE, name="Legs", tasks=PUSH)

    with pytest.raises(InvalidInputError):
        await workouts.update(ALICE, workout.id, **changes)

    assert await workouts.get(workout.id) == workout


async def test_the_names_of_the_exercises_are_tidied(workouts: WorkoutService) -> None:
    task = a_task(CLASSIC, (" Squat\n", sets((None, 10))))

    workout = await workouts.create(ALICE, name="Legs", tasks=(task,))

    assert [each.name for each in workout.tasks[0].exercises] == ["Squat"]


async def test_editing_keeps_what_is_not_mentioned_and_clears_what_is_none(
    workouts: WorkoutService, clock: FakeClock
) -> None:
    workout = await workouts.create(ALICE, name="Push", tasks=PUSH)
    described = await workouts.update(ALICE, workout.id, description="Monday")
    clock.advance(timedelta(minutes=1))

    renamed = await workouts.update(ALICE, workout.id, name="Heavy", description=None)
    shorter = await workouts.update(ALICE, workout.id, tasks=(FINISHER, BENCH))

    assert described == replace(workout, description="Monday")
    assert renamed == replace(workout, name="Heavy", updated_at=clock.now())
    assert as_sent(shorter) == (FINISHER, BENCH)
    assert shorter == replace(renamed, tasks=(workout.tasks[4], workout.tasks[0]))
    assert await workouts.get(workout.id) == shorter


async def test_the_workouts_of_each_user(workouts: WorkoutService) -> None:
    push, legs = [
        await workouts.create(ALICE, name=name, tasks=(SQUATS,)) for name in ("Push", "Legs")
    ]
    of_bob = await workouts.create(BOB, name="Push", tasks=(SQUATS,))

    assert await workouts.of_user(ALICE.id) == [push, legs]
    assert await workouts.of_user(BOB.id) == [of_bob]
    assert await workouts.of_user(ADMIN.id) == []


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_nobody_edits_the_workout_of_someone_else(
    workouts: WorkoutService, stranger: User
) -> None:
    workout = await workouts.create(ALICE, name="Push", tasks=PUSH)

    with pytest.raises(ForbiddenError):
        await workouts.update(stranger, workout.id, name="Hacked")

    assert await workouts.get(workout.id) == workout


async def test_only_the_owner_and_an_admin_can_delete_a_workout(
    workouts: WorkoutService, work: InMemoryUnitOfWork
) -> None:
    first, second, third = a_workout(ALICE), a_workout(ALICE), a_workout(ALICE)
    work.saved_workouts = {each.id: each for each in (first, second, third)}

    with pytest.raises(ForbiddenError):
        await workouts.delete(BOB, first.id)
    await workouts.delete(ALICE, first.id)
    await workouts.delete(ADMIN, second.id)

    assert await workouts.of_user(ALICE.id) == [third]


async def test_a_deleted_account_cannot_add_a_workout(
    workouts: WorkoutService, work: InMemoryUnitOfWork
) -> None:
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError, match="User not found"):
        await workouts.create(ALICE, name="Push", tasks=PUSH)
    assert work.saved_workouts == {}


async def test_what_does_not_exist(workouts: WorkoutService) -> None:
    for attempt in (
        workouts.get(uuid4()),
        workouts.update(ALICE, uuid4(), name="Push"),
        workouts.delete(ALICE, uuid4()),
    ):
        with pytest.raises(NotFoundError, match="Workout not found"):
            await attempt
    with pytest.raises(NotFoundError, match="User not found"):
        await workouts.of_user(uuid4())
