"""The exercises of each member through the API, on the real database."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, insert, select

from src.adapters.sqlalchemy.models import ExerciseRow, WorkoutExerciseRow
from src.container import Container
from tests.integration.helpers import Headers, add, bearer, register

API = "/api/v1"
EXERCISES, MINE = f"{API}/exercises", f"{API}/users/me/exercises"
NEVER_DONE = {"times_done": 0, "last_done_on": None, "best_set": None}


def path(exercise: dict[str, Any]) -> str:
    return f"{EXERCISES}/{exercise['id']}"


async def add_workout(
    client: httpx.AsyncClient, owner: Headers, name: str, *exercises: str | dict[str, Any]
) -> Any:
    """One task for each exercise."""
    tasks = [
        {
            "method": "classic",
            "exercises": [
                {"sets": [{"reps": 10}]} | ({"name": each} if isinstance(each, str) else each)
            ],
        }
        for each in exercises
    ]
    return await add(client, owner, "workouts", name=name, tasks=tasks)


async def mine(client: httpx.AsyncClient, user: Headers) -> dict[str, dict[str, Any]]:
    """By name, in the order of the answer."""
    response = await client.get(MINE, headers=user)
    assert response.status_code == 200, response.text
    return {each["name"]: each for each in response.json()}


async def names_in(client: httpx.AsyncClient, workout: dict[str, Any]) -> list[str]:
    found = (await client.get(f"{API}/workouts/{workout['id']}")).json()
    return [each["name"] for task in found["tasks"] for each in task["exercises"]]


async def test_the_exercises_of_the_workouts(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    push = await add_workout(client, alice, "Push", "Dips", {"name": "Écarté", "muscle": "chest"})
    await add_workout(client, alice, "Arms", "DIPS", "dips", "Curl")
    await add_workout(client, bob, "Push", "Squat")
    plank = await add(client, alice, "exercises", name=" Plank ", muscle="abs")

    exercises = await mine(client, alice)

    # In alphabetical order, whatever the accents.
    assert list(exercises) == ["Curl", "Dips", "Écarté", "Plank"]
    first, second = [task["exercises"][0]["exercise_id"] for task in push["tasks"]]
    assert exercises["Dips"] == NEVER_DONE | {
        "id": first,
        "name": "Dips",
        "muscle": None,
        "workouts": ["Push", "Arms"],
    }
    assert (exercises["Écarté"]["id"], exercises["Écarté"]["muscle"]) == (second, "chest")
    assert plank == {"id": plank["id"], "name": "Plank", "muscle": "abs"}
    assert exercises["Plank"] == NEVER_DONE | plank | {"workouts": []}
    assert list(await mine(client, bob)) == ["Squat"]


async def test_a_new_name_and_a_new_muscle_show_in_the_workouts(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    push = await add_workout(client, alice, "Push", "DC", "Dips")
    bench = (await mine(client, alice))["DC"]

    renamed = await client.patch(path(bench), json={"name": "Développé couché"}, headers=alice)
    filled = await client.patch(path(bench), json={"muscle": "chest"}, headers=alice)

    assert renamed.json() == {"id": bench["id"], "name": "Développé couché", "muscle": None}
    assert filled.json() == renamed.json() | {"muscle": "chest"}
    assert await names_in(client, push) == ["Développé couché", "Dips"]
    [task, _] = (await client.get(f"{API}/workouts/{push['id']}")).json()["tasks"]
    assert task["exercises"][0]["muscle"] == "chest"
    cleared = await client.patch(path(bench), json={"muscle": None}, headers=alice)
    assert cleared.json() == renamed.json()


async def test_the_muscles_of_several_exercises(client: httpx.AsyncClient, alice: Headers) -> None:
    await add_workout(client, alice, "Push", "Bench", {"name": "Dips", "muscle": "chest"}, "Plank")
    before = await mine(client, alice)
    wanted = {"Bench": "chest", "Dips": "triceps"}
    muscles = [
        {"exercise_id": before[name]["id"], "muscle": muscle} for name, muscle in wanted.items()
    ]

    refused = await client.put(
        f"{MINE}/muscles",
        json={"muscles": [*muscles, {"exercise_id": str(uuid4()), "muscle": "abs"}]},
        headers=alice,
    )
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_input")
    twice = [*muscles, muscles[0] | {"muscle": "back"}]
    refused = await client.put(f"{MINE}/muscles", json={"muscles": twice}, headers=alice)
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_input")
    assert await mine(client, alice) == before

    response = await client.put(f"{MINE}/muscles", json={"muscles": muscles}, headers=alice)

    after = await mine(client, alice)
    assert response.json() == list(after.values())
    assert after == {
        "Bench": before["Bench"] | {"muscle": "chest"},
        "Dips": before["Dips"] | {"muscle": "triceps"},
        "Plank": before["Plank"],
    }


async def test_merging_two_names_of_the_same_exercise(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    push = await add_workout(client, alice, "Push", "DC", "Dips", "Bench")
    legs = await add_workout(client, alice, "Legs", {"name": "DC", "muscle": "chest"})
    before = await mine(client, alice)

    response = await client.post(
        f"{path(before['DC'])}/merge", json={"name": "bench"}, headers=alice
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"id": before["Bench"]["id"], "name": "Bench", "muscle": "chest"}
    after = await mine(client, alice)
    assert list(after) == ["Bench", "Dips"]
    assert after["Bench"]["workouts"] == ["Push", "Legs"]
    assert await names_in(client, push) == ["Bench", "Dips", "Bench"]
    assert await names_in(client, legs) == ["Bench"]


async def test_deleting_an_exercise(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    push = await add_workout(client, alice, "Push", "Bench")
    bench, dips = (
        (await mine(client, alice))["Bench"],
        await add(client, alice, "exercises", name="Dips"),
    )

    assert (await client.delete(path(dips), headers=alice)).status_code == 204
    refused = await client.delete(path(bench), headers=alice)
    assert (refused.status_code, refused.json()["code"]) == (409, "exercise_in_use")
    assert await mine(client, alice) == {"Bench": bench}

    await client.delete(f"{API}/workouts/{push['id']}", headers=alice)
    # The exercise is still there without the workout.
    assert await mine(client, alice) == {"Bench": bench | {"workouts": []}}
    assert (await client.delete(path(bench), headers=alice)).status_code == 204
    async with container.database.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(ExerciseRow)) == 0


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"name": "DIPS"}, 409, "exercise_exists"),
        ({"name": " "}, 422, "invalid_input"),
        ({"name": "x" * 101}, 422, "invalid_input"),
        ({"name": "\0"}, 422, "validation_error"),
        ({"name": None}, 422, "validation_error"),
        ({"muscle": "heart"}, 422, "validation_error"),
    ],
)
async def test_the_same_values_are_refused_when_adding_and_when_editing(
    client: httpx.AsyncClient, alice: Headers, body: dict[str, object], status: int, code: str
) -> None:
    await add(client, alice, "exercises", name="Dips")
    plank = await add(client, alice, "exercises", name="Plank")
    before = await mine(client, alice)

    adding = await client.post(EXERCISES, json={"name": "Curl"} | body, headers=alice)
    editing = await client.patch(path(plank), json=body, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(status, code)] * 2
    assert await mine(client, alice) == before


@pytest.mark.parametrize("name", ["Unknown", "Plank", "PLANK", "Bench", " "])
async def test_what_an_exercise_cannot_merge_into(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, name: str
) -> None:
    plank = await add(client, alice, "exercises", name="Plank")
    await add(client, bob, "exercises", name="Bench")

    response = await client.post(f"{path(plank)}/merge", json={"name": name}, headers=alice)

    assert (response.status_code, response.json()["code"]) == (422, "invalid_input")
    assert list(await mine(client, alice)) == ["Plank"]


@pytest.mark.parametrize("name", ["DİPS", "STRASSE", "Straße", "ΟΔΟΣ", "e\u0301carte\u0301"])
async def test_a_name_that_python_and_the_database_do_not_lower_alike(
    client: httpx.AsyncClient, alice: Headers, name: str
) -> None:
    await add(client, alice, "exercises", name=name)

    for typed in (name, name.lower(), name.upper(), name):
        workout = await add_workout(client, alice, "Push", typed, typed)
        assert len(set(await names_in(client, workout))) == 1


async def test_a_new_name_typed_in_several_ways_in_the_same_workout(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    """The database says which ones are the same: for Python, the first two are not."""
    names: list[str | dict[str, Any]] = [
        "DİPS",
        "dips",
        {"name": "Dips", "muscle": "chest"},
        "Curl",
        "CURL",
    ]

    workout = await add_workout(client, alice, "Push", *names)

    assert await names_in(client, workout) == ["DİPS"] * 3 + ["Curl"] * 2
    exercises = await mine(client, alice)
    assert {name: each["muscle"] for name, each in exercises.items()} == {
        "Curl": None,
        "DİPS": "chest",
    }


async def test_the_order_of_the_exercises_that_have_the_same_name(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    """The one in the list, then those that left it, from the last changed to the first."""
    owner = UUID((await client.get(f"{API}/users/me", headers=alice)).json()["id"])
    # Their place in the table, and in time, is not the one of the answer.
    days = {"back": 2, "chest": 3, "triceps": 0, "biceps": 1, "abs": 4}
    async with container.database.engine.begin() as connection:
        for muscle, day in days.items():
            changed = datetime(2026, 12, 1 + day, tzinfo=UTC)
            await connection.execute(
                insert(ExerciseRow).values(
                    id=uuid4(),
                    owner_id=owner,
                    name="Pull",
                    muscle=muscle,
                    hidden=muscle != "triceps",
                    created_at=changed,
                    updated_at=changed,
                )
            )

    async with container.database.unit_of_work() as work:
        named = await work.exercises.named(owner, ["PULL"])

    assert [each.muscle for each in named["PULL"]] == ["triceps", "abs", "chest", "back", "biceps"]


async def test_two_exercises_with_the_same_name_at_the_same_time(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    """One of them left the list. Only the rules prevent it otherwise, so ask both together."""
    async with container.database.engine.begin() as connection:
        owner = (await client.get(f"{API}/users/me", headers=alice)).json()["id"]
        for muscle in ("chest", "back"):
            await connection.execute(
                insert(ExerciseRow).values(
                    id=uuid4(),
                    owner_id=owner,
                    name="Pull",
                    muscle=muscle,
                    hidden=True,
                    created_at=func.now(),
                    updated_at=func.now(),
                )
            )

    answers = await asyncio.gather(
        *(
            client.post(EXERCISES, json={"name": "PULL", "muscle": muscle}, headers=alice)
            for muscle in ("chest", "back", "biceps")
        )
    )

    assert sorted(each.status_code for each in answers) == [201, 409, 409]
    [created] = [each.json() for each in answers if each.status_code == 201]
    assert await mine(client, alice) == {
        "PULL": NEVER_DONE | created | {"workouts": []},
    }


async def test_two_workouts_that_add_the_same_exercise_together(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    for n in range(5):
        exercise, *workouts = await asyncio.gather(
            client.post(EXERCISES, json={"name": f"new {n}"}, headers=alice),
            *(add_workout(client, alice, "Push", f"New {n}", f"NEW {n}") for _ in range(4)),
        )

        assert exercise.status_code in (201, 409)
        ids = {e["exercise_id"] for w in workouts for t in w["tasks"] for e in t["exercises"]}
        assert len(ids) == 1
    assert len(await mine(client, alice)) == 5


async def test_an_exercise_that_disappears_while_a_workout_uses_it(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    for n in range(10):
        name = f"Dips {n}"
        used, other = [
            await add(client, alice, "exercises", name=each) for each in (name, f"Other {n}")
        ]
        gone = (
            client.delete(path(used), headers=alice)
            if n % 2
            else client.post(f"{path(used)}/merge", json={"name": other["name"]}, headers=alice)
        )

        answer, workout = await asyncio.gather(gone, add_workout(client, alice, "Push", name))

        # Whichever came first, the workout has its exercise.
        assert answer.status_code in (200, 204, 409), answer.text
        assert await names_in(client, workout) in ([name], [other["name"]])
    async with container.database.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(WorkoutExerciseRow)) == 10


async def test_an_account_deleted_while_its_exercises_change(
    client: httpx.AsyncClient, container: Container
) -> None:
    for n in range(10):
        user = bearer(await register(client, f"User{n}"))
        await add_workout(client, user, "Push", "DC", "Bench")
        bench = (await mine(client, user))["Bench"]

        deleted, *others = await asyncio.gather(
            client.delete(f"{API}/users/me", headers=user),
            client.post(EXERCISES, json={"name": "New"}, headers=user),
            client.patch(path(bench), json={"name": "Dips"}, headers=user),
            client.post(f"{path(bench)}/merge", json={"name": "DC"}, headers=user),
        )

        assert deleted.status_code == 204, deleted.text
        # Done before the account was deleted, or refused after.
        assert {answer.status_code for answer in others} <= {200, 201, 401, 404}
    async with container.database.engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(ExerciseRow)) == 0


async def test_nobody_else_sees_or_changes_them(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    await add_workout(client, alice, "Push", "Bench")
    before = await mine(client, alice)
    bench = before["Bench"]
    muscles = {"muscles": [{"exercise_id": bench["id"], "muscle": "chest"}]}
    attempts: list[tuple[str, str, dict[str, Any] | None]] = [
        ("PATCH", path(bench), {"name": "Hacked"}),
        ("POST", f"{path(bench)}/merge", {"name": "Dips"}),
        ("DELETE", path(bench), None),
    ]

    for stranger in (bob, admin):
        await add(client, stranger, "exercises", name="Dips")
        for method, url, body in attempts:
            response = await client.request(method, url, json=body, headers=stranger)
            # As if it did not exist, whatever the role.
            assert response.status_code == 404
            assert response.json() == {"code": "not_found", "message": "Exercise not found"}
            missing = url.replace(bench["id"], str(uuid4()))
            unknown = await client.request(method, missing, json=body, headers=stranger)
            assert (unknown.status_code, unknown.json()) == (404, response.json())
        response = await client.put(f"{MINE}/muscles", json=muscles, headers=stranger)
        assert (response.status_code, response.json()["code"]) == (422, "invalid_input")
        assert list(await mine(client, stranger)) == ["Dips"]

    for method, url, body in [
        *attempts,
        ("GET", MINE, None),
        ("PUT", f"{MINE}/muscles", muscles),
        ("POST", EXERCISES, {"name": "Dips"}),
    ]:
        response = await client.request(method, url, json=body)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")

    assert await mine(client, alice) == before
