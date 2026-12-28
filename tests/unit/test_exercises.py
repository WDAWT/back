"""Rules on exercises: each member has their own, once, whatever the workouts it is in."""

from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest

from src.domain.exceptions import (
    ExerciseExistsError,
    ExerciseInUseError,
    InvalidInputError,
    NotFoundError,
)
from src.domain.model.exercise import Exercise, Muscle, same_exercise
from src.domain.model.user import User
from src.domain.model.workout import TrainingMethod, Workout, WorkoutTask
from src.domain.services.exercises import ExerciseService
from src.domain.services.workouts import WorkoutService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, CREATED, a_log, a_task, done, sets

CHEST, BACK, TRICEPS = Muscle.CHEST, Muscle.BACK, Muscle.TRICEPS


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


@pytest.fixture
def exercises(work: InMemoryUnitOfWork, clock: FakeClock) -> ExerciseService:
    return ExerciseService(lambda: work, clock)


def of(name: str, muscle: Muscle | None = None) -> WorkoutTask:
    """A task with one exercise."""
    task = a_task(TrainingMethod.CLASSIC, (name, sets((20, 10))))
    return replace(task, exercises=tuple(replace(each, muscle=muscle) for each in task.exercises))


def shown(workout: Workout) -> list[tuple[str, Muscle | None]]:
    return [(each.name, each.muscle) for task in workout.tasks for each in task.exercises]


def saved(work: InMemoryUnitOfWork, owner: User = ALICE) -> dict[str, Exercise]:
    return {each.name: each for each in work.saved_exercises.values() if each.owner_id == owner.id}


def do(work: InMemoryUnitOfWork, exercise: Exercise) -> None:
    """Validates a workout with this exercise."""
    log = a_log(ALICE, (TrainingMethod.CLASSIC, {exercise.id: done((20, 10))}))
    work.saved_workout_logs[log.id] = log


async def test_a_workout_adds_the_exercises_that_it_names(
    workouts: WorkoutService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    workout = await workouts.create(ALICE, name="Push", tasks=(of(" Bench ", CHEST), of("Dips")))

    assert shown(workout) == [("Bench", CHEST), ("Dips", None)]
    ids = [each.exercise_id for task in workout.tasks for each in task.exercises]
    assert [each.id for each in saved(work).values()] == ids
    assert saved(work)["Bench"] == Exercise(
        id=saved(work)["Bench"].id,
        owner_id=ALICE.id,
        name="Bench",
        muscle=CHEST,
        created_at=clock.now(),
        updated_at=clock.now(),
    )


async def test_the_same_name_is_the_same_exercise_whatever_its_case(
    workouts: WorkoutService, work: InMemoryUnitOfWork
) -> None:
    push = await workouts.create(ALICE, name="Push", tasks=(of("Bench"), of("BENCH")))
    legs = await workouts.create(ALICE, name="Legs", tasks=(of("bench"), of("Squat")))
    of_bob = await workouts.create(BOB, name="Mine", tasks=(of("bench"),))
    edited = await workouts.update(ALICE, legs.id, tasks=(of("bencH"),))

    # Written as it was the first time.
    assert shown(push) == [("Bench", None)] * 2
    assert shown(legs) == [("Bench", None), ("Squat", None)]
    assert shown(edited) == [("Bench", None)]
    assert {*saved(work)} == {"Bench", "Squat"}
    # Bob has his own.
    assert shown(of_bob) == [("bench", None)]
    assert saved(work, BOB)["bench"].id != saved(work)["Bench"].id


async def test_a_workout_fills_a_muscle_but_never_replaces_it(
    workouts: WorkoutService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    push = await workouts.create(ALICE, name="Push", tasks=(of("Bench"),))
    clock.advance(timedelta(minutes=1))

    filled = await workouts.create(ALICE, name="Push", tasks=(of("bench", CHEST), of("bench")))
    after = saved(work)["Bench"]
    refused = await workouts.create(ALICE, name="Push", tasks=(of("bench", BACK),))

    assert shown(filled) == [("Bench", CHEST)] * 2
    assert shown(refused) == [("Bench", CHEST)]
    assert shown(await workouts.get(push.id)) == [("Bench", CHEST)]
    assert after.updated_at == clock.now()
    assert saved(work) == {"Bench": after}


async def test_a_workout_that_is_refused_adds_no_exercise(
    workouts: WorkoutService, work: InMemoryUnitOfWork
) -> None:
    with pytest.raises(InvalidInputError):
        await workouts.create(ALICE, name="Push", tasks=(of("Bench"), of("")))

    assert work.saved_exercises == {}


async def test_an_exercise_used_again_comes_back_in_the_list(
    workouts: WorkoutService, exercises: ExerciseService, work: InMemoryUnitOfWork
) -> None:
    dips = await exercises.create(ALICE, name="Dips", muscle=CHEST)
    do(work, dips)
    await exercises.delete(ALICE, dips.id)
    assert saved(work)["Dips"].hidden

    await workouts.create(ALICE, name="Push", tasks=(of("dips"),))

    assert saved(work) == {"Dips": dips}


async def test_adding_an_exercise(
    exercises: ExerciseService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    dips = await exercises.create(ALICE, name=" Dips\n", muscle=CHEST)
    plank = await exercises.create(ALICE, name="Plank")

    assert dips == Exercise(
        id=dips.id,
        owner_id=ALICE.id,
        name="Dips",
        muscle=CHEST,
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert plank.muscle is None
    with pytest.raises(ExerciseExistsError):
        await exercises.create(ALICE, name="DIPS", muscle=BACK)
    for refused in ("", " \n", "x" * 101):
        with pytest.raises(InvalidInputError, match="name of an exercise"):
            await exercises.create(ALICE, name=refused)
    assert saved(work) == {"Dips": dips, "Plank": plank}


async def test_adding_an_exercise_that_left_the_list(
    exercises: ExerciseService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    dips = await exercises.create(ALICE, name="Dips", muscle=CHEST)
    do(work, dips)
    await exercises.delete(ALICE, dips.id)
    clock.advance(timedelta(days=1))

    back = await exercises.create(ALICE, name="DIPS")

    # The same one, so its history comes back too.
    assert back == replace(dips, name="DIPS", updated_at=clock.now())
    assert saved(work) == {"DIPS": back}
    # Saying the same muscle changes nothing.
    await exercises.delete(ALICE, dips.id)
    assert (await exercises.create(ALICE, name="Dips", muscle=CHEST)).id == dips.id
    assert len(work.saved_exercises) == 1


async def removed(
    exercises: ExerciseService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    name: str,
    muscle: Muscle | None,
) -> Exercise:
    """One that was done, then deleted. The next one is deleted later."""
    exercise = await exercises.create(ALICE, name=name, muscle=muscle)
    do(work, exercise)
    clock.advance(timedelta(minutes=1))
    await exercises.delete(ALICE, exercise.id)
    return work.saved_exercises[exercise.id]


async def test_another_muscle_makes_another_exercise(
    workouts: WorkoutService,
    exercises: ExerciseService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    """What was done stays with the exercise that was deleted, and with its muscle."""
    former = await removed(exercises, work, clock, "Dips", CHEST)
    logs = dict(work.saved_workout_logs)

    new = await exercises.create(ALICE, name="dips", muscle=TRICEPS)

    assert (new.id != former.id, new.muscle, new.hidden) == (True, TRICEPS, False)
    assert work.saved_exercises == {former.id: former, new.id: new}
    assert work.saved_workout_logs == logs
    assert [each.exercise for each in await exercises.of_user(ALICE)] == [new]

    # From now on, this name is the one in the list, whatever the muscle.
    with pytest.raises(ExerciseExistsError):
        await exercises.create(ALICE, name="Dips", muscle=CHEST)
    push = await workouts.create(ALICE, name="Push", tasks=(of("Dips", CHEST),))
    assert shown(push) == [("dips", TRICEPS)]
    assert work.saved_exercises == {former.id: former, new.id: new}


async def test_a_workout_can_also_name_another_exercise(
    workouts: WorkoutService,
    exercises: ExerciseService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    former = await removed(exercises, work, clock, "Dips", CHEST)

    # The first one does not say its muscle: the second one speaks for both.
    push = await workouts.create(ALICE, name="Push", tasks=(of("Dips"), of("DIPS", TRICEPS)))

    [first, second] = [each for task in push.tasks for each in task.exercises]
    assert (first.exercise_id, first.muscle) == (second.exercise_id, TRICEPS)
    assert first.exercise_id != former.id
    assert work.saved_exercises[former.id] == former
    assert len(work.saved_exercises) == 2


async def test_which_one_comes_back(
    exercises: ExerciseService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    """Several can have left the list with the same name."""
    unknown = await removed(exercises, work, clock, "Dips", None)
    # The owner says at last what the former one worked.
    chest = await exercises.create(ALICE, name="Dips", muscle=CHEST)
    assert chest.id == unknown.id
    await exercises.delete(ALICE, chest.id)
    triceps = await removed(exercises, work, clock, "Dips", TRICEPS)

    for muscle, expected in ((CHEST, chest), (TRICEPS, triceps), (None, triceps)):
        back = await exercises.create(ALICE, name="Dips", muscle=muscle)
        assert (back.id, back.muscle) == (expected.id, expected.muscle)
        clock.advance(timedelta(minutes=1))
        await exercises.delete(ALICE, back.id)
    assert len(work.saved_exercises) == 2


def test_the_one_that_a_name_means() -> None:
    chest, back, unknown = [
        Exercise(uuid4(), ALICE.id, "Dips", CREATED, CREATED, muscle, hidden=True)
        for muscle in (CHEST, BACK, None)
    ]
    listed = replace(back, hidden=False)

    assert same_exercise([], CHEST) is None
    assert same_exercise([], None) is None
    assert same_exercise([listed, chest], CHEST) is listed
    assert same_exercise([back, chest], None) is back
    assert same_exercise([unknown, back, chest], CHEST) is chest
    assert same_exercise([back, unknown], CHEST) is unknown
    assert same_exercise([back], CHEST) is None


async def test_a_new_name_shows_everywhere(
    workouts: WorkoutService,
    exercises: ExerciseService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    push = await workouts.create(ALICE, name="Push", tasks=(of("Bench"), of("Dips")))
    bench = saved(work)["Bench"]
    clock.advance(timedelta(minutes=1))

    renamed = await exercises.update(ALICE, bench.id, name=" Bench press ", muscle=CHEST)

    assert renamed == replace(bench, name="Bench press", muscle=CHEST, updated_at=clock.now())
    assert shown(await workouts.get(push.id)) == [("Bench press", CHEST), ("Dips", None)]
    # Only the case changes: it is still the same name.
    assert (await exercises.update(ALICE, bench.id, name="BENCH PRESS")).muscle is CHEST
    assert (await exercises.update(ALICE, bench.id, muscle=None)).muscle is None


async def test_a_name_that_is_refused(exercises: ExerciseService, work: InMemoryUnitOfWork) -> None:
    dips, bench = [await exercises.create(ALICE, name=name) for name in ("Dips", "Bench")]

    with pytest.raises(ExerciseExistsError):
        await exercises.update(ALICE, bench.id, name="dips")
    with pytest.raises(InvalidInputError, match="name of an exercise"):
        await exercises.update(ALICE, bench.id, name="")

    assert saved(work) == {"Dips": dips, "Bench": bench}


async def test_the_name_of_an_exercise_that_left_the_list(
    exercises: ExerciseService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    former = await removed(exercises, work, clock, "Dips", CHEST)
    same, other = [
        await exercises.create(ALICE, name=name, muscle=muscle)
        for name, muscle in (("Bench dips", CHEST), ("Bar dips", TRICEPS))
    ]

    # It may be the same exercise: its owner can merge them.
    with pytest.raises(ExerciseExistsError):
        await exercises.update(ALICE, same.id, name="Dips")
    # The muscle can change at the same time.
    with pytest.raises(ExerciseExistsError):
        await exercises.update(ALICE, other.id, name="Dips", muscle=CHEST)
    # Not with another muscle: nothing of the former one moves to this one.
    with pytest.raises(InvalidInputError, match="no other exercise with this name"):
        await exercises.merge(ALICE, other.id, "Dips")
    renamed = await exercises.update(ALICE, other.id, name="Dips")

    assert work.saved_exercises == {former.id: former, same.id: same, other.id: renamed}
    # What the two share is only a name.
    assert (await exercises.update(ALICE, former.id, muscle=BACK)).hidden
    assert (await exercises.update(ALICE, other.id, muscle=BACK)).name == "Dips"


async def test_the_muscles_of_several_exercises(
    exercises: ExerciseService, work: InMemoryUnitOfWork
) -> None:
    dips, bench, plank = [
        await exercises.create(ALICE, name=name) for name in ("Dips", "Bench", "Plank")
    ]
    of_bob = await exercises.create(BOB, name="Dips")

    await exercises.set_muscles(ALICE, [(dips.id, CHEST), (bench.id, BACK)])

    assert {name: each.muscle for name, each in saved(work).items()} == {
        "Dips": CHEST,
        "Bench": BACK,
        "Plank": None,
    }
    for stranger in (uuid4(), of_bob.id):
        with pytest.raises(InvalidInputError, match="does not exist, or belongs"):
            await exercises.set_muscles(ALICE, [(plank.id, CHEST), (stranger, CHEST)])
    with pytest.raises(InvalidInputError, match="once"):
        await exercises.set_muscles(ALICE, [(plank.id, CHEST), (plank.id, BACK)])
    assert saved(work)["Plank"] == plank
    assert saved(work, BOB) == {"Dips": of_bob}


@pytest.mark.parametrize(
    ("merged_muscle", "kept_muscle", "muscle"),
    [(CHEST, None, CHEST), (CHEST, BACK, BACK), (None, BACK, BACK), (None, None, None)],
)
async def test_merging_two_exercises(
    workouts: WorkoutService,
    exercises: ExerciseService,
    work: InMemoryUnitOfWork,
    merged_muscle: Muscle | None,
    kept_muscle: Muscle | None,
    muscle: Muscle | None,
) -> None:
    push = await workouts.create(ALICE, name="Push", tasks=(of("D.C.", merged_muscle), of("Dips")))
    legs = await workouts.create(ALICE, name="Legs", tasks=(of("Bench", kept_muscle),))
    merged, kept = saved(work)["D.C."], saved(work)["Bench"]
    do(work, merged)

    assert await exercises.merge(ALICE, merged.id, " bench") == replace(kept, muscle=muscle)

    assert {*saved(work)} == {"Bench", "Dips"}
    assert shown(await workouts.get(push.id)) == [("Bench", muscle), ("Dips", None)]
    assert shown(await workouts.get(legs.id)) == [("Bench", muscle)]
    # The history of both is now the same.
    [log] = work.saved_workout_logs.values()
    assert [each.exercise_id for _, each in log.exercises] == [kept.id]


async def test_merging_into_an_exercise_that_left_the_list(
    workouts: WorkoutService, exercises: ExerciseService, work: InMemoryUnitOfWork
) -> None:
    dips = await exercises.create(ALICE, name="Dips")
    do(work, dips)
    await exercises.delete(ALICE, dips.id)
    await workouts.create(ALICE, name="Push", tasks=(of("Dip"),))

    await exercises.merge(ALICE, saved(work)["Dip"].id, "Dips")

    # It is in a workout again.
    assert saved(work) == {"Dips": dips}


async def test_correcting_the_muscle_then_merging_takes_the_history_back(
    exercises: ExerciseService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    former = await removed(exercises, work, clock, "Dips", CHEST)
    # Added again with a wrong muscle, and done once.
    added = await exercises.create(ALICE, name="dips", muscle=TRICEPS)
    do(work, added)

    with pytest.raises(InvalidInputError, match="no other exercise with this name"):
        await exercises.merge(ALICE, added.id, "Dips")
    # Nothing moves by itself: it could not be undone.
    await exercises.update(ALICE, added.id, muscle=CHEST)
    assert {*work.saved_exercises} == {former.id, added.id}

    kept = await exercises.merge(ALICE, added.id, "dips")

    assert kept == replace(former, hidden=False, updated_at=clock.now())
    assert work.saved_exercises == {former.id: kept}
    done = [
        each.exercise_id for log in work.saved_workout_logs.values() for _, each in log.exercises
    ]
    assert done == [former.id] * 2


async def test_an_exercise_only_merges_into_another_one_of_the_same_member(
    exercises: ExerciseService, work: InMemoryUnitOfWork
) -> None:
    dips = await exercises.create(ALICE, name="Dips")
    await exercises.create(BOB, name="Bench")

    for name in ("Bench", "dips", "Unknown"):
        with pytest.raises(InvalidInputError, match="no other exercise with this name"):
            await exercises.merge(ALICE, dips.id, name)
    with pytest.raises(InvalidInputError, match="name of an exercise"):
        await exercises.merge(ALICE, dips.id, "")

    assert saved(work) == {"Dips": dips}


async def test_deleting_an_exercise(
    workouts: WorkoutService,
    exercises: ExerciseService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    push = await workouts.create(ALICE, name="Push", tasks=(of("Bench"),))
    bench, dips = saved(work)["Bench"], await exercises.create(ALICE, name="Dips")
    do(work, bench)

    # Never done.
    await exercises.delete(ALICE, dips.id)
    assert saved(work) == {"Bench": bench}
    with pytest.raises(ExerciseInUseError):
        await exercises.delete(ALICE, bench.id)
    assert saved(work) == {"Bench": bench}

    await workouts.delete(ALICE, push.id)
    # Deleting a workout keeps its exercises.
    assert saved(work) == {"Bench": bench}
    clock.advance(timedelta(minutes=1))
    await exercises.delete(ALICE, bench.id)
    assert saved(work) == {"Bench": replace(bench, hidden=True, updated_at=clock.now())}


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_the_exercises_are_private(
    exercises: ExerciseService, work: InMemoryUnitOfWork, stranger: User
) -> None:
    dips, bench = [await exercises.create(ALICE, name=name) for name in ("Dips", "Bench")]

    for exercise_id in (dips.id, uuid4()):
        for attempt in (
            exercises.update(stranger, exercise_id, name="Hacked"),
            exercises.merge(stranger, exercise_id, "Bench"),
            exercises.delete(stranger, exercise_id),
        ):
            # The same answer as for one that does not exist.
            with pytest.raises(NotFoundError, match="Exercise not found"):
                await attempt

    assert saved(work) == {"Dips": dips, "Bench": bench}


async def test_a_deleted_account_cannot_add_an_exercise(
    exercises: ExerciseService, work: InMemoryUnitOfWork
) -> None:
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError, match="User not found"):
        await exercises.create(ALICE, name="Dips")
    assert work.saved_exercises == {}
