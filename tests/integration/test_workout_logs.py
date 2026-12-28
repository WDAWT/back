"""Validated workouts through the API, on the real database."""

import asyncio
import random
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from src.adapters.sqlalchemy.models import (
    WorkoutLogExerciseRow,
    WorkoutLogRow,
    WorkoutLogSetRow,
)
from src.container import Container
from src.domain.model.exercise import Exercise, LoggedSet
from src.domain.model.workout import MADE_OF, TrainingMethod, Workout
from src.domain.model.workout_log import LoggedExercise, LoggedTask, WorkoutLog
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.integration.helpers import (
    Headers,
    add,
    ago,
    bearer,
    before_reading,
    count_queries,
    register,
)

API = "/api/v1"
LOGS, MINE = f"{API}/workout-logs", f"{API}/users/me/workout-logs"
TASKS = [
    {
        "method": "top_set",
        "exercises": [
            {"name": "Bench", "muscle": "chest", "sets": [{"weight_kg": 60, "reps": 5}] * 3}
        ],
    },
    {
        "method": "superset",
        "rounds": 3,
        "rest_seconds": 60,
        "exercises": [
            {"name": "Dips", "sets": [{"reps": 10}]},
            {"name": "Curl", "sets": [{"weight_kg": 12.5, "reps": 10}]},
        ],
    },
]


def sets(*each: tuple[float | None, int]) -> list[dict[str, Any]]:
    return [{"weight_kg": weight, "reps": reps} for weight, reps in each]


@pytest.fixture
async def push(client: httpx.AsyncClient, alice: Headers) -> Any:
    return await add(client, alice, "workouts", name="Push", tasks=TASKS)


def ids_of(workout: dict[str, Any]) -> list[str]:
    return [each["exercise_id"] for task in workout["tasks"] for each in task["exercises"]]


def done(workout: dict[str, Any], *weights: tuple[float | None, int]) -> dict[str, Any]:
    """The bench of this workout, alone. Yesterday."""
    bench = {"exercise_id": ids_of(workout)[0], "sets": sets(*weights)}
    return {"done_on": ago(1), "tasks": [{"method": "top_set", "exercises": [bench]}]}


async def validate(
    client: httpx.AsyncClient, user: Headers, workout: dict[str, Any], **body: object
) -> Any:
    return await add(client, user, f"workouts/{workout['id']}/logs", **body)


async def mine(client: httpx.AsyncClient, user: Headers, **params: Any) -> Any:
    response = await client.get(MINE, params=params, headers=user)
    assert response.status_code == 200, response.text
    return response.json()


async def test_validating_a_workout(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    bench, dips, curl = ids_of(push)
    first = await validate(
        client, alice, push, **done(push, (60, 5), (50, 8)) | {"done_on": ago(8)}
    )
    tasks = [
        {
            "method": "top_set",
            "exercises": [{"exercise_id": bench, "sets": sets((62.5, 5), (50, 9), (50, 7))}],
        },
        {
            "method": "superset",
            "exercises": [
                {"exercise_id": dips, "sets": sets((None, 10), (None, 9))},
                {"exercise_id": curl, "sets": sets((12.5, 10))},
            ],
        },
    ]

    log = await validate(client, alice, push, done_on=ago(1), tasks=tasks)

    def shown(*each: tuple[float | None, int], records: tuple[int, ...] = ()) -> list[Any]:
        return [one | {"is_record": n in records} for n, one in enumerate(sets(*each))]

    last_time = {"done_on": ago(8), "method": "top_set", "sets": sets((60, 5), (50, 8))}
    assert log == {
        "id": log["id"],
        "workout_id": push["id"],
        "workout_name": "Push",
        "done_on": ago(1),
        "set_count": 6,
        # The two others have no muscle yet.
        "muscles": [{"muscle": "chest", "sets": 3}],
        "improved_exercises": 1,
        "records": [
            {
                "exercise_id": bench,
                "name": "Bench",
                "method": "top_set",
                "weight_kg": 62.5,
                "reps": 5,
            }
        ],
        "tasks": [
            {
                "method": "top_set",
                "exercises": [
                    {
                        "exercise_id": bench,
                        "name": "Bench",
                        "muscle": "chest",
                        "sets": shown((62.5, 5), (50, 9), (50, 7), records=(0,)),
                        "previous": last_time,
                    }
                ],
            },
            {
                "method": "superset",
                "exercises": [
                    {
                        "exercise_id": dips,
                        "name": "Dips",
                        "muscle": None,
                        "sets": shown((None, 10), (None, 9)),
                        "previous": None,
                    },
                    {
                        "exercise_id": curl,
                        "name": "Curl",
                        "muscle": None,
                        "sets": shown((12.5, 10)),
                        "previous": None,
                    },
                ],
            },
        ],
    }
    assert (await client.get(f"{LOGS}/{log['id']}", headers=alice)).json() == log
    assert await mine(client, alice) == {
        "items": [log, first],
        "total": 2,
        "workout_names": ["Push"],
    }
    # The workout did not change.
    assert (await client.get(f"{API}/workouts/{push['id']}")).json() == push


async def test_what_to_start_from(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    url = f"{API}/workouts/{push['id']}/last-performances"
    bench, dips, curl = ids_of(push)
    await validate(client, alice, push, **done(push, (60, 5), (50, 8)) | {"done_on": ago(3)})
    alone = [{"method": "classic", "exercises": [{"exercise_id": dips, "sets": sets((None, 9))}]}]
    await validate(client, alice, push, done_on=ago(1), tasks=alone)

    response = await client.get(url, headers=alice)
    earlier = await client.get(url, params={"until": ago(2)}, headers=alice)

    def expected(last_dips: object) -> dict[str, Any]:
        last_bench = {"done_on": ago(3), "method": "top_set", "sets": sets((60, 5), (50, 8))}
        return {
            "tasks": [
                {
                    "method": "top_set",
                    "exercises": [{"exercise_id": bench, "name": "Bench", "last": last_bench}],
                },
                {
                    "method": "superset",
                    "exercises": [
                        {"exercise_id": dips, "name": "Dips", "last": last_dips},
                        {"exercise_id": curl, "name": "Curl", "last": None},
                    ],
                },
            ]
        }

    # Never done in a superset, so the last time with another method.
    last_dips = {"done_on": ago(1), "method": "classic", "sets": sets((None, 9))}
    assert (response.status_code, response.json()) == (200, expected(last_dips))
    assert earlier.json() == expected(None)


async def test_what_to_compare_with_when_correcting(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    dips = ids_of(push)[1]
    alone = [{"method": "classic", "exercises": [{"exercise_id": dips, "sets": sets((None, 9))}]}]
    await validate(client, alice, push, done_on=ago(3), tasks=alone)
    alone = [alone[0] | {"method": "drop_set"}]
    log = await validate(client, alice, push, done_on=ago(1), tasks=alone)
    # Even without the workout.
    await client.delete(f"{API}/workouts/{push['id']}", headers=alice)
    url = f"{LOGS}/{log['id']}/last-performances"

    response = await client.get(url, headers=alice)
    earlier = await client.get(url, params={"until": ago(4)}, headers=alice)

    def expected(last: object) -> dict[str, Any]:
        exercises = [{"exercise_id": dips, "name": "Dips", "last": last}]
        return {"tasks": [{"method": "drop_set", "exercises": exercises}]}

    last = {"done_on": ago(3), "method": "classic", "sets": sets((None, 9))}
    assert (response.status_code, response.json()) == (200, expected(last))
    assert earlier.json() == expected(None)
    # Unlike the records, which only compare with the same method.
    assert log["tasks"][0]["exercises"][0]["previous"] is None


async def test_the_history(client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]) -> None:
    legs = await add(client, alice, "workouts", name="legs", tasks=TASKS)
    first, second, third, oldest = [
        await validate(client, alice, workout, **done(push, (60, reps)) | {"done_on": ago(days)})
        for reps, (workout, days) in enumerate(((push, 5), (legs, 3), (push, 3), (push, 9)), 1)
    ]

    async def found(**params: Any) -> tuple[list[str], int]:
        page = await mine(client, alice, **params)
        assert page["workout_names"] == ["legs", "Push"]
        return [each["id"] for each in page["items"]], page["total"]

    everything = [third["id"], second["id"], first["id"], oldest["id"]]
    assert await found() == (everything, 4)
    assert await found(limit=2, offset=1) == (everything[1:3], 4)
    assert await found(workout_id=push["id"], limit=1) == ([third["id"]], 3)
    assert await found(workout_name="legs") == ([second["id"]], 1)

    # What was done outlives the workout, and keeps the name of that day.
    await client.patch(f"{API}/workouts/{push['id']}", json={"name": "Chest"}, headers=alice)
    await client.delete(f"{API}/workouts/{legs['id']}", headers=alice)
    items = (await mine(client, alice))["items"]
    assert [each["workout_name"] for each in items] == ["Push", "legs", "Push", "Push"]
    assert items[1] == second | {"workout_id": None}
    assert await found(workout_name="legs") == ([second["id"]], 1)
    for wrong in ({"workout_name": "\0"}, {"workout_id": "legs"}, {"limit": 0}, {"offset": -1}):
        response = await client.get(MINE, params=wrong, headers=alice)
        assert (response.status_code, response.json()["code"]) == (422, "validation_error")


async def test_a_longer_page_takes_no_more_queries(
    client: httpx.AsyncClient, alice: Headers, container: Container, push: dict[str, Any]
) -> None:
    for weight in range(60, 63):
        await validate(client, alice, push, **done(push, (weight, 5), (50, 8)))
    queries = count_queries(container)

    assert len((await mine(client, alice, limit=1))["items"]) == 1
    one = queries()
    for _ in range(5):
        await validate(client, alice, push, **done(push, (60, 5), (50, 8)))
    queries()
    assert len((await mine(client, alice))["items"]) == 8

    assert one == queries() < 12


async def test_correcting_and_deleting(
    client: httpx.AsyncClient, alice: Headers, container: Container, push: dict[str, Any]
) -> None:
    log = await validate(client, alice, push, **done(push, (60, 5), (50, 8)))
    url = f"{LOGS}/{log['id']}"

    moved = await client.patch(url, json={"done_on": ago(2)}, headers=alice)
    corrected = await client.patch(
        url, json={"tasks": done(push, (65, 5))["tasks"] * 2}, headers=alice
    )

    assert moved.json() == log | {"done_on": ago(2)}
    assert corrected.json()["set_count"] == 2
    assert (await client.get(url, headers=alice)).json() == corrected.json()
    assert (await client.delete(url, headers=alice)).status_code == 204
    assert (await client.get(url, headers=alice)).status_code == 404
    async with container.database.engine.connect() as connection:
        for row_type in (WorkoutLogRow, WorkoutLogExerciseRow, WorkoutLogSetRow):
            assert await connection.scalar(select(func.count()).select_from(row_type)) == 0


async def test_the_longest_one(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    # 50 rounds of a circuit of 20 exercises.
    circuit = [{"exercise_id": ids_of(push)[0], "sets": sets(*[(20, 10)] * 50)}] * 20
    tasks = [{"method": "circuit", "exercises": circuit}]

    log = await validate(client, alice, push, done_on=ago(1), tasks=tasks)

    assert log["set_count"] == 1000
    assert (await client.get(f"{LOGS}/{log['id']}", headers=alice)).json() == log


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"done_on": ago(-1)}, "future_workout"),
        ({"done_on": "1999-12-31"}, "invalid_input"),
        ({"done_on": "yesterday"}, "validation_error"),
        ({"done_on": None}, "validation_error"),
        ({"tasks": []}, "empty_workout_log"),
        ({"tasks": None}, "validation_error"),
        ({"exercises": []}, "invalid_task"),
        ({"exercises": [{"sets": []}]}, "invalid_task"),
        ({"exercises": [{}, {}]}, "invalid_task"),
        ({"exercises": [{}] * 21}, "validation_error"),
        ({"exercises": [{"exercise_id": str(uuid4())}]}, "invalid_input"),
        ({"exercises": [{"exercise_id": "Bench"}]}, "validation_error"),
        ({"exercises": [{"sets": sets((60, 5)) * 51}]}, "validation_error"),
        ({"exercises": [{"sets": sets((60, 0))}]}, "invalid_task"),
        ({"exercises": [{"sets": sets((60, 40_000))}]}, "invalid_task"),
        ({"exercises": [{"sets": [{"reps": 8.5}]}]}, "validation_error"),
        ({"exercises": [{"sets": [{"weight_kg": 60}]}]}, "validation_error"),
        ({"exercises": [{"sets": sets((0, 5))}]}, "invalid_task"),
        ({"exercises": [{"sets": sets((60.1234, 5))}]}, "invalid_task"),
        ({"exercises": [{"sets": sets((1e30, 5))}]}, "invalid_task"),
        ({"method": "back_off"}, "validation_error"),
    ],
    ids=lambda value: str(value)[:70],
)
async def test_the_same_values_are_refused_when_validating_and_when_correcting(
    client: httpx.AsyncClient,
    alice: Headers,
    push: dict[str, Any],
    changes: dict[str, Any],
    code: str,
) -> None:
    valid = done(push, (60, 5))
    log = await validate(client, alice, push, **valid)
    [task] = valid["tasks"]
    [bench] = task["exercises"]
    if "exercises" in changes:
        changed = [bench | each for each in changes["exercises"]]
        changes = {"tasks": [task | {"exercises": changed}]}
    elif "method" in changes:
        changes = {"tasks": [task | changes]}

    adding = await client.post(
        f"{API}/workouts/{push['id']}/logs", json=valid | changes, headers=alice
    )
    editing = await client.patch(f"{LOGS}/{log['id']}", json=changes, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    assert (await mine(client, alice))["items"] == [log]


async def test_a_weight_with_thousands_of_zeros(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    body = done(push, (60, 5))
    body["tasks"][0]["exercises"][0]["sets"][0]["weight_kg"] = "60." + "0" * 20_000

    log = await validate(client, alice, push, **body)

    assert log["tasks"][0]["exercises"][0]["sets"] == [
        {"weight_kg": 60, "reps": 5, "is_record": False}
    ]


async def test_nobody_else_sees_or_changes_them(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers, push: dict[str, Any]
) -> None:
    body = done(push, (60, 5))
    log = await validate(client, alice, push, **body)
    url, of_the_workout = f"{LOGS}/{log['id']}", f"{API}/workouts/{push['id']}"
    attempts: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", url, None),
        ("GET", f"{url}/last-performances", None),
        ("PATCH", url, {"done_on": ago(2)}),
        ("DELETE", url, None),
    ]

    for stranger in (bob, admin):
        for method, path, json in attempts:
            response = await client.request(method, path, json=json, headers=stranger)
            # As if it did not exist, whatever the role.
            assert response.status_code == 404
            assert response.json()["message"] == "Validated workout not found"
            missing = await client.request(
                method, path.replace(log["id"], str(uuid4())), json=json, headers=stranger
            )
            assert (missing.status_code, missing.json()) == (404, response.json())
        for method, path, json in (
            ("POST", f"{of_the_workout}/logs", body),
            ("GET", f"{of_the_workout}/last-performances", None),
        ):
            response = await client.request(method, path, json=json, headers=stranger)
            assert (response.status_code, response.json()["code"]) == (403, "forbidden")
        assert await mine(client, stranger, workout_id=push["id"]) == {
            "items": [],
            "total": 0,
            "workout_names": [],
        }
        # Nor with one of the exercises of Alice, in their own workout.
        own = await add(client, stranger, "workouts", name="Push", tasks=TASKS)
        response = await client.post(
            f"{API}/workouts/{own['id']}/logs", json=body, headers=stranger
        )
        assert (response.status_code, response.json()["code"]) == (422, "invalid_input")

    for method, path, json in (
        *attempts,
        ("GET", MINE, None),
        ("POST", f"{of_the_workout}/logs", body),
        ("GET", f"{of_the_workout}/last-performances", None),
    ):
        response = await client.request(method, path, json=json)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")
    # The workout is public, but not what Alice does with it.
    assert "log" not in (await client.get(of_the_workout)).text
    assert (await client.get(url, headers=alice)).json() == log


async def test_what_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    body = {"done_on": ago(1), "tasks": []}
    for method, path, json, message in (
        ("POST", f"workouts/{uuid4()}/logs", body, "Workout not found"),
        ("GET", f"workouts/{uuid4()}/last-performances", None, "Workout not found"),
        ("GET", f"workout-logs/{uuid4()}", None, "Validated workout not found"),
        ("PATCH", f"workout-logs/{uuid4()}", {}, "Validated workout not found"),
        ("DELETE", f"workout-logs/{uuid4()}", None, "Validated workout not found"),
    ):
        response = await client.request(method, f"{API}/{path}", json=json, headers=alice)
        assert response.status_code == 404
        assert response.json() == {"code": "not_found", "message": message}


async def test_an_exercise_keeps_its_history(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    async def exercises() -> dict[str, Any]:
        found = (await client.get(f"{API}/users/me/exercises", headers=alice)).json()
        return {each["name"]: each for each in found}

    bench, dips, _ = ids_of(push)
    for days, weights in ((9, [(60, 5), (50, 8)]), (3, [(55, 5), (60, 6), (60, 4)])):
        body = done(push, *weights) | {"done_on": ago(days)}
        body["tasks"] *= 2
        await validate(client, alice, push, **body)
    assert (await exercises())["Bench"] == {
        "id": bench,
        "name": "Bench",
        "muscle": "chest",
        "workouts": ["Push"],
        # Twice in each of the two workouts.
        "times_done": 2,
        "last_done_on": ago(3),
        "best_set": {"weight_kg": 60, "reps": 6},
    }

    # Another name of the same exercise.
    alone = [{"method": "classic", "exercises": [{"exercise_id": dips, "sets": sets((70, 1))}]}]
    await validate(client, alice, push, done_on=ago(1), tasks=alone)
    merge = await client.post(
        f"{API}/exercises/{dips}/merge", json={"name": "bench"}, headers=alice
    )
    assert merge.status_code == 200, merge.text
    merged = (await exercises())["Bench"]
    assert (merged["times_done"], merged["best_set"]) == (3, {"weight_kg": 70, "reps": 1})
    assert "Dips" not in await exercises()
    [newest, *_] = (await mine(client, alice))["items"]
    [exercise] = newest["tasks"][0]["exercises"]
    assert (exercise["exercise_id"], exercise["name"]) == (bench, "Bench")

    # It leaves the list, and not the history.
    await client.delete(f"{API}/workouts/{push['id']}", headers=alice)
    before = await mine(client, alice)
    assert (await client.delete(f"{API}/exercises/{bench}", headers=alice)).status_code == 204
    assert set(await exercises()) == {"Curl"}
    assert await mine(client, alice) == before
    # Until it is used again.
    await add(client, alice, "exercises", name="BENCH")
    assert (await exercises())["BENCH"] == merged | {"name": "BENCH", "workouts": []}


async def test_an_exercise_added_again_for_another_muscle(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    """The bug of v0.7.0: the former sets went to the new muscle with their exercise."""

    async def volume() -> dict[str, int]:
        response = await client.post(
            f"{API}/users/me/charts/preview",
            params={"week": ago(1)},
            json={"indicators": ["volume"]},
            headers=alice,
        )
        assert response.status_code == 200, response.text
        return {row["muscle"]: row["sets"] for row in response.json()["week"]["muscles"]}

    async def trained() -> list[tuple[str, str, str]]:
        """From the last workout to the first."""
        return [
            (each["exercise_id"], each["name"], each["muscle"])
            for log in (await mine(client, alice))["items"]
            for task in log["tasks"]
            for each in task["exercises"]
        ]

    bench = ids_of(push)[0]
    await validate(client, alice, push, **done(push, (60, 5), (60, 5)))
    await client.delete(f"{API}/workouts/{push['id']}", headers=alice)
    assert (await client.delete(f"{API}/exercises/{bench}", headers=alice)).status_code == 204

    # Through a workout, as most exercises are added.
    [task, _] = TASKS
    changed = [task | {"exercises": [task["exercises"][0] | {"muscle": "triceps"}]}]  # type: ignore[index, operator]
    again = await add(client, alice, "workouts", name="Push", tasks=changed)
    new = ids_of(again)[0]

    assert new != bench
    assert await trained() == [(bench, "Bench", "chest")]
    assert await volume() == {"chest": 2}
    listed = (await client.get(f"{API}/users/me/exercises", headers=alice)).json()
    [found] = [each for each in listed if each["name"] == "Bench"]
    assert (found["id"], found["muscle"]) == (new, "triceps")
    assert (found["times_done"], found["best_set"]) == (0, None)
    path = f"{API}/workouts/{again['id']}/last-performances"
    [first] = (await client.get(path, headers=alice)).json()["tasks"]
    assert [each["last"] for each in first["exercises"]] == [None]

    # Heavier than ever, but the first time of this one: there is nothing to beat.
    log = await validate(client, alice, again, **done(again, (70, 10)))
    assert log["records"] == []
    assert {*await trained()} == {(new, "Bench", "triceps"), (bench, "Bench", "chest")}
    assert await volume() == {"chest": 2, "triceps": 1}

    # The former one comes back with its own muscle, once the new one leaves its place.
    await client.delete(f"{API}/workouts/{again['id']}", headers=alice)
    assert (await client.delete(f"{API}/exercises/{new}", headers=alice)).status_code == 204
    back = await add(client, alice, "exercises", name="Bench", muscle="chest")
    assert back["id"] == bench
    assert await volume() == {"chest": 2, "triceps": 1}


async def test_the_history_of_a_deleted_exercise_comes_back_by_merging(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    """It was added again with a wrong muscle, and done before the correction."""
    former = ids_of(push)[0]
    await validate(client, alice, push, **done(push, (60, 5)))
    await client.delete(f"{API}/workouts/{push['id']}", headers=alice)
    await client.delete(f"{API}/exercises/{former}", headers=alice)
    [task, _] = TASKS
    changed = [task | {"exercises": [task["exercises"][0] | {"muscle": "triceps"}]}]  # type: ignore[index, operator]
    again = await add(client, alice, "workouts", name="Push", tasks=changed)
    await validate(client, alice, again, **done(again, (70, 5)))
    path = f"{API}/exercises/{ids_of(again)[0]}"

    refused = await client.post(f"{path}/merge", json={"name": "Bench"}, headers=alice)
    await client.patch(path, json={"muscle": "chest"}, headers=alice)
    merged = await client.post(f"{path}/merge", json={"name": "Bench"}, headers=alice)

    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_input")
    assert merged.json() == {"id": former, "name": "Bench", "muscle": "chest"}
    listed = (await client.get(f"{API}/users/me/exercises", headers=alice)).json()
    [found] = [each for each in listed if each["name"] == "Bench"]
    assert (found["id"], found["times_done"]) == (former, 2)
    assert found["workouts"] == ["Push"]


@pytest.mark.parametrize(
    ("table", "nth"),
    # The first query on the logs is the one that starts the snapshot.
    [("workout_log_exercises", 1), ("workout_log_sets", 1), ("workout_logs", 2)],
)
async def test_one_that_changes_while_it_is_read(
    client: httpx.AsyncClient,
    alice: Headers,
    container: Container,
    push: dict[str, Any],
    table: str,
    nth: int,
) -> None:
    await validate(client, alice, push, **done(push, (55, 5)) | {"done_on": ago(8)})
    log = await validate(client, alice, push, **done(push, (60, 5)))
    page = await mine(client, alice)

    async def change() -> None:
        tasks = done(push, (50, 5), (40, 5))["tasks"] * 2
        for each in page["items"]:
            changed = await client.patch(
                f"{LOGS}/{each['id']}", json={"tasks": tasks}, headers=alice
            )
            assert changed.status_code == 200, changed.text

    left = before_reading(container, table, change, nth=nth)
    response = await mine(client, alice)

    assert not left
    # As it was when the request started, and not half of each version.
    assert response == page
    assert (response["items"][0], len(log["records"])) == (log, 1)


async def test_simultaneous_changes(client: httpx.AsyncClient) -> None:
    for n in range(12):
        user = bearer(await register(client, f"User{n}"))
        push = await add(client, user, "workouts", name="Push", tasks=TASKS)
        log = await validate(client, user, push, **done(push, (60, 5)))
        url, workout = f"{LOGS}/{log['id']}", f"{API}/workouts/{push['id']}"
        body, bench = done(push, (70, 5)), f"{API}/exercises/{ids_of(push)[0]}"
        attempts: list[tuple[str, str, object]] = [
            ("POST", f"{workout}/logs", body),
            ("PATCH", url, {"tasks": body["tasks"] * 2}),
            ("POST", f"{bench}/merge", {"name": "Dips"}),
            ("DELETE", workout, None),
            ("DELETE", url, None),
        ]
        if n % 2:
            attempts.append(("DELETE", f"{API}/users/me", None))
        random.Random(n).shuffle(attempts)  # noqa: S311

        answers = await asyncio.gather(
            *(
                client.request(method, path, json=json, headers=user)
                for method, path, json in attempts
            )
        )

        # Done, or refused because another one came first.
        assert {answer.status_code for answer in answers} <= {200, 201, 204, 401, 404, 422}
        if not n % 2:
            assert (await mine(client, user))["total"] <= 1


async def test_the_database_compares_like_the_rules_do(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    """The queries give the same answer as the repository in memory, on 120 random workouts."""
    me = UUID((await client.get(f"{API}/users/me", headers=alice)).json()["id"])
    # Repeatable, and without any secret.
    chance = random.Random(7)  # noqa: S311
    saved = datetime(2027, 1, 1, tzinfo=UTC)
    exercises = [Exercise(uuid4(), me, f"E{n}", saved, saved) for n in range(4)]

    def one_task() -> LoggedTask:
        method = chance.choice([*TrainingMethod])
        (_, most), _ = MADE_OF[method]
        return LoggedTask(
            method,
            tuple(
                LoggedExercise(
                    chance.choice(exercises).id,
                    tuple(
                        LoggedSet(
                            chance.randint(1, 12),
                            chance.choice([None, Decimal(20), Decimal("22.5"), Decimal(25)]),
                        )
                        for _ in range(chance.randint(1, 4))
                    ),
                )
                for _ in range(chance.randint(1, min(most, 4)))
            ),
        )

    workouts = [Workout(uuid4(), me, name, (), saved, saved) for name in ("Push", "Legs")]
    logs = [
        WorkoutLog(
            id=uuid4(),
            owner_id=me,
            # Some of them were done with another workout of the same name, which is gone.
            workout_id=chance.choice([workout.id, None]),
            workout_name=workout.name,
            # Several on the same day, and some of them saved at the same moment.
            done_on=date(2026, 1, 1) + timedelta(days=chance.randint(0, 60)),
            tasks=tuple(one_task() for _ in range(chance.randint(1, 3))),
            created_at=saved + timedelta(hours=chance.randint(0, 5)),
            updated_at=saved,
        ).naming({each.id: each for each in exercises})
        for workout in chance.choices(workouts, k=120)
    ]
    memory = InMemoryUnitOfWork()
    for each in (memory, container.database.unit_of_work()):
        async with each as work:
            for exercise in exercises:
                await work.exercises.add(exercise)
            for workout in workouts:
                await work.workouts.add(workout)
            for log in logs:
                await work.workout_logs.add(log)
            await work.commit()

    async with memory as expected, container.database.unit_of_work() as found:
        page = await found.workout_logs.page(me, 100, 5)
        assert page == await expected.workout_logs.page(me, 100, 5)
        ours = await found.workout_logs.before(page.items)
        theirs = await expected.workout_logs.before(page.items)
        for log in page.items:
            keys = {(exercise.exercise_id, method) for method, exercise in log.exercises}
            assert ours[log.id].last_times == theirs[log.id].last_times
            assert set(ours[log.id].last_times) <= keys
            # The real one only reads what can be compared with these workouts.
            assert ours[log.id].bests.items() <= theirs[log.id].bests.items()
        asked = {(each.id, method) for each in exercises for method in TrainingMethod}
        for days in range(61):
            until, log = date(2026, 1, 1) + timedelta(days=days), logs[days]
            for before in (None, log):
                assert await found.workout_logs.last_times(
                    asked, until, before=before
                ) == await expected.workout_logs.last_times(asked, until, before=before)
        assert await found.exercises.summaries(me) == await expected.exercises.summaries(me)

        assert {each.track: each for each in await found.workout_logs.traces(me)} == {
            each.track: each for each in await expected.workout_logs.traces(me)
        }
        for since in (date(2026, 1, 1), date(2026, 2, 1), date(2027, 1, 1)):
            lifts = await found.workout_logs.lifts(me, since)
            others = await expected.workout_logs.lifts(me, since)
            assert [replace(x, intensity=0) for x in lifts] == [
                replace(x, intensity=0) for x in others
            ]
            assert [x.intensity for x in lifts] == pytest.approx([x.intensity for x in others])
