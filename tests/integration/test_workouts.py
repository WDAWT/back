"""Workouts through the API, on the real database."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete, insert, select

from src.adapters.sqlalchemy.models import (
    WorkoutExerciseRow,
    WorkoutRow,
    WorkoutSetRow,
    WorkoutTaskRow,
)
from src.container import Container
from tests.integration.helpers import Headers, add, bearer, before_reading, register

API = "/api/v1"
WORKOUTS = f"{API}/workouts"
MINE = f"{API}/users/me/workouts"


def path(workout: dict[str, Any]) -> str:
    return f"{WORKOUTS}/{workout['id']}"


def a_set(
    weight: float | None, reps: int, rest: int | None = None, reps_max: int | None = None
) -> dict[str, Any]:
    return {"weight_kg": weight, "reps": reps, "reps_max": reps_max, "rest_seconds": rest}


def an_exercise(name: str, *sets: dict[str, Any], muscle: str | None = None) -> dict[str, Any]:
    return {"name": name, "muscle": muscle, "sets": list(sets)}


def a_task(
    method: str, *exercises: dict[str, Any], rounds: int | None = None, rest: int | None = None
) -> dict[str, Any]:
    return {
        "method": method,
        "rounds": rounds,
        "rest_seconds": rest,
        "exercises": list(exercises),
    }


def tasks_of(workout: dict[str, Any]) -> list[dict[str, Any]]:
    """As they were sent: without the ids of the exercises."""
    return [
        task
        | {
            "exercises": [
                {name: value for name, value in exercise.items() if name != "exercise_id"}
                for exercise in task["exercises"]
            ]
        }
        for task in workout["tasks"]
    ]


CURL, DIPS = an_exercise("Curl", a_set(12.5, 12)), an_exercise("Dips", a_set(None, 10))
SQUATS = a_task("classic", an_exercise("Squat", *[a_set(80, 10, 120)] * 4))
# One of each method, as the maintainer approved them.
EVERY_METHOD = [
    a_task(
        "top_set",
        an_exercise(
            "Bench", a_set(60, 5, 180), a_set(50, 8, 120, 12), a_set(50, 8), muscle="chest"
        ),
    ),
    SQUATS,
    a_task("bi_set", CURL, DIPS, rounds=3, rest=90),
    a_task("drop_set", an_exercise("Triceps", a_set(25, 10, 0), a_set(20.125, 10), a_set(15, 9))),
    a_task("superset", DIPS, CURL, rounds=4, rest=60),
    a_task("circuit", DIPS, CURL, an_exercise("Plank", a_set(None, 1)), rounds=50, rest=0),
]


async def add_workout(client: httpx.AsyncClient, owner: Headers, name: str = "Push") -> Any:
    return await add(client, owner, "workouts", name=name, tasks=EVERY_METHOD)


async def test_a_workout_comes_back_as_it_was_sent(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    workout = await add(
        client, alice, "workouts", name=" Push ", description="Monday", tasks=EVERY_METHOD
    )

    me = (await client.get(f"{API}/users/me", headers=alice)).json()
    assert workout == {
        "id": workout["id"],
        "owner_id": me["id"],
        "name": "Push",
        "description": "Monday",
        "tasks": workout["tasks"],
    }
    assert tasks_of(workout) == EVERY_METHOD
    # Workouts are public.
    assert (await client.get(path(workout))).json() == workout
    assert (await client.get(f"{API}/users/{me['id']}/workouts")).json() == [workout]
    assert (await client.get(MINE, headers=alice)).json() == [workout]


async def test_the_order_does_not_depend_on_how_the_rows_are_stored(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    workout = await add_workout(client, alice)
    # Writes the same rows again, from the last to the first.
    async with container.database.engine.begin() as connection:
        stored = {
            row_type: await connection.execute(
                select(*row_type.__table__.columns).order_by(row_type.position.desc())
            )
            for row_type in (WorkoutTaskRow, WorkoutExerciseRow, WorkoutSetRow)
        }
        await connection.execute(delete(WorkoutTaskRow))
        for row_type, rows in stored.items():
            await connection.execute(insert(row_type), [dict(row) for row in rows.mappings()])

    assert (await client.get(path(workout))).json() == workout


async def test_what_can_be_left_out(client: httpx.AsyncClient, alice: Headers) -> None:
    workout = await add(
        client,
        alice,
        "workouts",
        name="Legs",
        tasks=[{"method": "classic", "exercises": [{"name": "Squat", "sets": [{"reps": 10}]}]}],
    )

    assert workout["description"] is None
    assert tasks_of(workout) == [a_task("classic", an_exercise("Squat", a_set(None, 10)))]


async def test_the_workouts_of_each_user(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    of_alice = [await add_workout(client, alice, name) for name in "ABCDEF"]
    of_bob = await add_workout(client, bob)

    # From the first created to the last, whatever changes.
    of_alice[0] |= {"name": "Z"}
    await client.patch(path(of_alice[0]), json={"name": "Z"}, headers=alice)
    assert (await client.get(MINE, headers=alice)).json() == of_alice
    assert (await client.get(MINE, headers=bob)).json() == [of_bob]


async def test_editing_only_changes_what_is_sent(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    async def tasks() -> list[object]:
        async with container.database.engine.connect() as connection:
            return list(await connection.scalars(select(WorkoutTaskRow.id)))

    workout = await add_workout(client, alice)
    before = await tasks()

    renamed = await client.patch(
        path(workout), json={"name": "Heavy", "description": "Friday"}, headers=alice
    )
    same = await client.patch(path(workout), json={"tasks": EVERY_METHOD}, headers=alice)
    assert set(await tasks()) == set(before)
    backwards = await client.patch(
        path(workout), json={"tasks": EVERY_METHOD[::-1], "description": None}, headers=alice
    )
    shorter = await client.patch(path(workout), json={"tasks": [SQUATS]}, headers=alice)

    assert renamed.json() == workout | {"name": "Heavy", "description": "Friday"}
    assert same.json() == renamed.json()
    assert backwards.json() == workout | {"name": "Heavy", "tasks": workout["tasks"][::-1]}
    assert shorter.json() == backwards.json() | {"tasks": [workout["tasks"][1]]}
    assert (await client.get(path(workout))).json() == shorter.json()
    # Nothing is left of the former tasks.
    assert len(await tasks()) == 1
    async with container.database.engine.connect() as connection:
        changed = select(WorkoutRow.updated_at > WorkoutRow.created_at)
        assert await connection.scalar(changed) is True


async def test_the_longest_workout(client: httpx.AsyncClient, alice: Headers) -> None:
    exercises = [an_exercise(f"Exercise {n}", a_set(20, 10)) for n in range(20)]
    longest = [a_task("circuit", *exercises, rounds=50, rest=3600)] * 50

    workout = await add(client, alice, "workouts", name="Endless", tasks=longest)
    edited = await client.patch(path(workout), json={"tasks": longest[1:]}, headers=alice)

    # Twenty exercises, and not a thousand.
    assert tasks_of(workout) == longest
    assert len({each["exercise_id"] for t in workout["tasks"] for each in t["exercises"]}) == 20
    assert edited.json() == workout | {"tasks": workout["tasks"][1:]}
    assert (await client.get(path(workout))).json() == edited.json()


async def test_a_weight_with_thousands_of_zeros(client: httpx.AsyncClient, alice: Headers) -> None:
    [task] = one_set(weight_kg="20." + "0" * 20_000)["tasks"]

    workout = await add(client, alice, "workouts", name="Legs", tasks=[task])

    assert workout["tasks"][0]["exercises"][0]["sets"] == [a_set(20, 10, 60)]


def one_task(**changes: object) -> dict[str, Any]:
    return {"tasks": [a_task("bi_set", CURL, DIPS, rounds=3, rest=90) | changes]}


def one_exercise(**changes: object) -> dict[str, Any]:
    return {"tasks": [a_task("classic", CURL | changes)]}


def one_set(**changes: object) -> dict[str, Any]:
    return one_exercise(sets=[a_set(20, 10, 60) | changes])


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"tasks": []}, "empty_workout"),
        ({"tasks": None}, "validation_error"),
        ({"tasks": [SQUATS] * 51}, "validation_error"),
        ({"name": None}, "validation_error"),
        ({"name": ""}, "invalid_input"),
        ({"name": "\0"}, "validation_error"),
        ({"description": "x" * 2001}, "invalid_input"),
        # What each method is made of is the subject of the unit tests.
        (one_task(method="classic"), "invalid_task"),
        (one_task(method="circuit", exercises=[CURL]), "invalid_task"),
        (one_task(method="giant_set"), "validation_error"),
        (one_task(method=None), "validation_error"),
        (one_task(rounds=None), "invalid_task"),
        (one_task(rounds=51), "invalid_task"),
        (one_task(rounds=2.5), "validation_error"),
        (one_task(rest_seconds=3601), "invalid_task"),
        (one_task(exercises=[]), "invalid_task"),
        (one_task(exercises=None), "validation_error"),
        (one_task(method="circuit", exercises=[CURL] * 21), "validation_error"),
        (one_exercise(name=" "), "invalid_task"),
        (one_exercise(name="x" * 101), "invalid_task"),
        (one_exercise(name="\0"), "validation_error"),
        (one_exercise(sets=[]), "invalid_task"),
        (one_exercise(sets=[a_set(20, 10)] * 51), "validation_error"),
        (one_set(reps=0), "invalid_task"),
        (one_set(reps=40_000), "invalid_task"),
        (one_set(reps=None), "validation_error"),
        (one_set(reps_max=10), "invalid_task"),
        (one_set(reps_max=9), "invalid_task"),
        (one_set(reps_max=40_000), "invalid_task"),
        (one_set(reps_max=10.5), "validation_error"),
        (one_exercise(muscle="heart"), "validation_error"),
        (one_set(weight_kg=0), "invalid_task"),
        (one_set(weight_kg=12.3456), "invalid_task"),
        (one_set(weight_kg=1e30), "invalid_task"),
        (one_set(weight_kg="heavy"), "validation_error"),
        (one_set(rest_seconds=-1), "invalid_task"),
    ],
    ids=lambda value: str(value)[:70],
)
async def test_the_same_values_are_refused_when_adding_and_when_editing(
    client: httpx.AsyncClient, alice: Headers, changes: dict[str, object], code: str
) -> None:
    workout = await add_workout(client, alice)

    adding = await client.post(
        WORKOUTS, json={"name": "Legs", "tasks": [SQUATS]} | changes, headers=alice
    )
    editing = await client.patch(path(workout), json=changes, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    assert (await client.get(MINE, headers=alice)).json() == [workout]


async def test_the_message_names_the_wrong_task(client: httpx.AsyncClient, alice: Headers) -> None:
    tasks = [*EVERY_METHOD, a_task("superset", CURL, rounds=3, rest=60)]

    response = await client.post(WORKOUTS, json={"name": "Push", "tasks": tasks}, headers=alice)

    assert response.json() == {
        "code": "invalid_task",
        "message": "Task 7. The number of exercises must be 2.",
    }


@pytest.mark.parametrize("read_all", [True, False])
@pytest.mark.parametrize("table", ["workout_tasks", "workout_exercises", "workout_sets"])
async def test_a_workout_that_changes_while_it_is_read(
    client: httpx.AsyncClient, alice: Headers, container: Container, table: str, read_all: bool
) -> None:
    workout = await add_workout(client, alice)

    async def change() -> None:
        changed = await client.patch(path(workout), json={"tasks": [SQUATS]}, headers=alice)
        assert changed.status_code == 200, changed.text

    left = before_reading(container, table, change)
    url = f"{API}/users/{workout['owner_id']}/workouts" if read_all else path(workout)
    response = await client.get(url)

    assert not left
    # As it was when the request started, and not half of each version.
    assert response.json() == ([workout] if read_all else workout)
    assert tasks_of((await client.get(path(workout))).json()) == [SQUATS]


async def test_simultaneous_changes_never_mix(client: httpx.AsyncClient, alice: Headers) -> None:
    """Each version has its own methods, exercises and sets."""
    workout = await add_workout(client, alice)
    versions = [
        [a_task("circuit", *[an_exercise(f"{n}", a_set(n, n))] * (n + 1), rounds=n, rest=n)] * n
        for n in range(1, 6)
    ] + [[a_task("classic", an_exercise(f"{n}", *[a_set(n, n)] * n))] * (7 - n) for n in (1, 6)]
    known = [EVERY_METHOD, *versions]

    for _ in range(4):
        *edited, mine, one = await asyncio.gather(
            *(client.patch(path(workout), json={"tasks": v}, headers=alice) for v in versions),
            client.get(MINE, headers=alice),
            client.get(path(workout)),
        )
        assert [answer.status_code for answer in edited] == [200] * len(versions)
        assert [tasks_of(answer.json()) for answer in edited] == versions
        assert tasks_of(mine.json()[0]) in known
        assert tasks_of(one.json()) in known
        assert tasks_of((await client.get(path(workout))).json()) in versions


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_a_workout_changes_after_what_its_owner_is_already_doing(
    client: httpx.AsyncClient, alice: Headers, container: Container, method: str
) -> None:
    """Otherwise, it could wait for a day that waits for it, and one of the two would fail."""
    workout = await add_workout(client, alice)
    body = {"name": "Legs"} if method == "PATCH" else None

    async with container.database.unit_of_work() as work:
        await work.users.lock(UUID(workout["owner_id"]))
        change = asyncio.create_task(
            client.request(method, path(workout), json=body, headers=alice)
        )
        # Long enough to be over if it did not wait.
        await asyncio.wait([change], timeout=0.5)
        assert not change.done()

    assert (await change).is_success


async def test_an_account_deleted_while_its_workouts_change(
    client: httpx.AsyncClient, container: Container
) -> None:
    for n in range(10):
        user = bearer(await register(client, f"User{n}"))
        push, legs = [await add_workout(client, user, name) for name in ("Push", "Legs")]

        deleted, *others = await asyncio.gather(
            client.delete(f"{API}/users/me", headers=user),
            client.post(WORKOUTS, json={"name": "New", "tasks": EVERY_METHOD}, headers=user),
            client.patch(path(push), json={"tasks": [SQUATS]}, headers=user),
            client.delete(path(legs), headers=user),
        )

        assert deleted.status_code == 204, deleted.text
        # Done before the account was deleted, or refused after.
        assert {answer.status_code for answer in others} <= {200, 201, 204, 401, 404}
    async with container.database.engine.connect() as connection:
        assert (await connection.scalars(select(WorkoutTaskRow.id))).all() == []


@pytest.fixture
async def attempts(
    client: httpx.AsyncClient, alice: Headers
) -> AsyncIterator[dict[str, dict[str, Any]]]:
    """Every request that changes a workout of Alice, which is unchanged at the end."""
    workout = await add_workout(client, alice)
    yield {
        "edit": {"method": "PATCH", "url": path(workout), "json": {"name": "Hacked"}},
        "empty": {"method": "PATCH", "url": path(workout), "json": {"tasks": []}},
        "delete": {"method": "DELETE", "url": path(workout)},
    }
    assert (await client.get(path(workout))).json() == workout


async def test_a_visitor_changes_nothing(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]]
) -> None:
    attempts["add"] = {"method": "POST", "url": WORKOUTS, "json": {"name": "Push"}}
    attempts["read their own"] = {"method": "GET", "url": MINE}

    for name, request in attempts.items():
        response = await client.request(**request)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token"), (
            name
        )


async def test_another_user_changes_nothing(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]], bob: Headers
) -> None:
    for name, request in attempts.items():
        response = await client.request(**request, headers=bob)
        assert (response.status_code, response.json()["code"]) == (403, "forbidden"), name


async def test_an_admin_can_only_delete(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]], alice: Headers, admin: Headers
) -> None:
    del attempts["delete"]
    for name, request in attempts.items():
        response = await client.request(**request, headers=admin)
        assert response.status_code == 403, name

    workout = await add_workout(client, alice)
    assert (await client.delete(path(workout), headers=admin)).status_code == 204
    assert (await client.get(path(workout))).status_code == 404


async def test_what_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    missing = f"{WORKOUTS}/{uuid4()}"

    for response in (
        await client.get(missing),
        await client.patch(missing, json={"name": "Push"}, headers=alice),
        await client.delete(missing, headers=alice),
    ):
        assert response.status_code == 404
        assert response.json() == {"code": "not_found", "message": "Workout not found"}
    unknown_user = await client.get(f"{API}/users/{uuid4()}/workouts")
    assert unknown_user.status_code == 404
    assert unknown_user.json()["message"] == "User not found"
