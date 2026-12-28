"""Charts through the API, on the real database."""

import asyncio
import json
import random
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from src.adapters.sqlalchemy.models import ChartExerciseRow, ChartRow
from src.container import Container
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
CHARTS, MINE = f"{API}/charts", f"{API}/users/me/charts"
ORDER, PREVIEW = f"{MINE}/order", f"{MINE}/preview"
SETTINGS: dict[str, Any] = {
    "muscles": ["chest"],
    "methods": ["classic", "top_set"],
    "workouts": ["Push"],
    "indicators": ["heaviest_weight", "best_set_reps"],
    "split": "exercise",
    "form": "line",
    "by": "session",
    "unit": "percent",
    "period": "all",
    "goal": 62.5,
    "points": False,
    "trend": True,
    "zero": True,
    "colors": {"muscle:chest": 2, "workout:Été 💪": 6},
}
LEFT_OPEN: dict[str, Any] = {
    "muscles": [],
    "methods": [],
    "workouts": [],
    "indicators": ["heaviest_weight"],
    "split": None,
    "form": None,
    "by": None,
    "unit": "real",
    "period": None,
    "goal": None,
    "points": True,
    "trend": False,
    "zero": False,
    "colors": {},
}


@pytest.fixture
async def push(client: httpx.AsyncClient, alice: Headers) -> Any:
    """Bench and dips, with their identifiers by name."""
    exercises = [
        {"name": "Bench", "muscle": "chest", "sets": [{"weight_kg": 60, "reps": 5}]},
        {"name": "Dips", "sets": [{"reps": 10}]},
    ]
    tasks = [{"method": "superset", "rounds": 1, "rest_seconds": 0, "exercises": exercises}]
    workout = await add(client, alice, "workouts", name="Push", tasks=tasks)
    [task] = workout["tasks"]
    return workout | {each["name"]: each["exercise_id"] for each in task["exercises"]}


async def validate(
    client: httpx.AsyncClient,
    user: Headers,
    workout: dict[str, Any],
    days: int,
    *weights: tuple[float | None, int],
    exercise: str = "Bench",
    method: str = "classic",
) -> Any:
    sets = [{"weight_kg": weight, "reps": reps} for weight, reps in weights]
    done = {"exercise_id": workout[exercise], "sets": sets}
    tasks = [{"method": method, "exercises": [done]}]
    return await add(client, user, f"workouts/{workout['id']}/logs", done_on=ago(days), tasks=tasks)


async def mine(client: httpx.AsyncClient, user: Headers, period: str = "12w") -> Any:
    response = await client.get(MINE, params={"period": period}, headers=user)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_chart_with_its_numbers(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    await validate(client, alice, push, 9, (80, 5), (60, 8), method="top_set")
    await validate(client, alice, push, 2, (82.5, 4), (60, 10), method="top_set")
    bench = {"id": push["Bench"], "name": "Bench", "muscle": "chest"}

    chart = await add(client, alice, "charts", exercise_ids=[push["Bench"]], name=" Bench ")

    def curve(method: str, *points: tuple[int, float, int, float]) -> dict[str, Any]:
        found = [
            {"day": ago(days), "value": weight, "change": change, "weight_kg": weight, "reps": reps}
            for days, weight, reps, change in points
        ]
        return {
            "key": f"{push['Bench']}:{method}",
            "muscle": None,
            "exercise": bench,
            "method": method,
            "has_other_methods": False,
            "workout": None,
            "series": [{"indicator": "heaviest_weight", "points": found}],
        }

    data = chart["data"]
    assert chart == LEFT_OPEN | {
        "id": chart["id"],
        "name": "Bench",
        "exercises": [bench],
        "data": {
            "period": "12w",
            "starts_on": data["starts_on"],
            "ends_on": ago(0),
            "split": "method",
            "form": "line",
            "by": "session",
            "splits": ["method", "exercise", "workout"],
            "forms": ["line", "bar"],
            "methods": ["top_set", "back_off"],
            "workouts": [{"name": "Push", "is_deleted": False}],
            "needs_choice": False,
            "has_history": True,
            "exercises_without_muscle": [],
            "curves": [
                curve("top_set", (9, 80, 5, 0), (2, 82.5, 4, 3.12)),
                curve("back_off", (9, 60, 8, 0), (2, 60, 10, 0)),
            ],
            "hidden_curves": 0,
            "week": None,
        },
    }
    assert await mine(client, alice) == [chart]
    body = {"exercise_ids": [push["Bench"]]}
    preview = await client.post(PREVIEW, json=body, headers=alice)
    assert (preview.status_code, preview.json()) == (200, data)

    # Once the workout is deleted, what was done stays.
    await client.delete(f"{API}/workouts/{push['id']}", headers=alice)
    [after] = await mine(client, alice)
    assert after["data"] == data | {"workouts": [{"name": "Push", "is_deleted": True}]}


async def test_the_sets_of_a_week(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    await validate(client, alice, push, 7, (60, 5), (60, 5), (60, 5))
    await validate(client, alice, push, 0, (60, 5), (60, 5))
    await validate(client, alice, push, 0, (None, 5), exercise="Dips")

    week = (await add(client, alice, "charts", indicators=["volume"]))["data"]
    earlier = await client.post(
        PREVIEW, params={"week": ago(7)}, json={"indicators": ["volume"]}, headers=alice
    )

    dips = {"id": push["Dips"], "name": "Dips", "muscle": None}
    assert (week["form"], week["curves"], week["exercises_without_muscle"]) == ("week", [], [dips])
    # Its muscle can still be chosen once it has left the list.
    await client.delete(f"{API}/workouts/{push['id']}", headers=alice)
    assert (await client.delete(f"{API}/exercises/{dips['id']}", headers=alice)).status_code == 204
    chosen = {"muscles": [{"exercise_id": dips["id"], "muscle": "triceps"}]}
    response = await client.put(f"{API}/users/me/exercises/muscles", json=chosen, headers=alice)
    assert [each["name"] for each in response.json()] == ["Bench"]
    [after] = await mine(client, alice)
    assert after["data"]["exercises_without_muscle"] == []
    assert [row["muscle"] for row in after["data"]["week"]["muscles"]] == ["chest", "triceps"]

    def shown(sets: int) -> list[dict[str, Any]]:
        exercises = [{"name": "Bench", "sets": sets}]
        return [{"muscle": "chest", "sets": sets, "usual_sets": 3, "exercises": exercises}]

    assert (week["week"]["has_earlier"], week["week"]["muscles"]) == (True, shown(2))
    before = earlier.json()["week"]
    assert (before["has_earlier"], before["muscles"]) == (False, shown(3))
    assert before["starts_on"] < week["week"]["starts_on"] <= ago(0)


async def test_more_charts_take_no_more_queries(
    client: httpx.AsyncClient, alice: Headers, container: Container, push: dict[str, Any]
) -> None:
    await validate(client, alice, push, 7, (60, 5), (60, 5))
    await add(client, alice, "charts", exercise_ids=[push["Bench"]])
    queries = count_queries(container)

    assert len(await mine(client, alice)) == 1
    one = queries()
    for indicators in (["volume"], ["workouts"], ["intensity", "volume"]):
        await add(client, alice, "charts", indicators=indicators)
        await add(client, alice, "charts", exercise_ids=[push["Bench"]], indicators=indicators)
    await validate(client, alice, push, 1, (None, 5), exercise="Dips")
    queries()
    assert len(await mine(client, alice)) == 7

    assert one == queries() < 10


async def test_every_setting_is_kept(
    client: httpx.AsyncClient, alice: Headers, container: Container, push: dict[str, Any]
) -> None:
    ids = [push["Dips"], push["Bench"]]

    chart = await add(client, alice, "charts", name="All", exercise_ids=ids, **SETTINGS)

    def settings(of: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in of.items() if key not in {"id", "data"}}

    expected = SETTINGS | {
        "name": "All",
        "exercises": [
            {"id": push["Dips"], "name": "Dips", "muscle": None},
            {"id": push["Bench"], "name": "Bench", "muscle": "chest"},
        ],
    }
    assert settings(chart) == expected
    assert await mine(client, alice) == [chart]

    # What is not sent does not change, whatever else does.
    url, other = f"{CHARTS}/{chart['id']}", LEFT_OPEN | {"indicators": ["volume"]}
    for field, value in other.items():
        edited = await client.patch(url, json={field: value}, headers=alice)
        assert edited.status_code == 200, edited.text
        expected |= {field: value}
        assert settings(edited.json()) == expected
    for new, exercises in ((ids[1:], ["Bench"]), (ids, ["Dips", "Bench"]), ([], [])):
        edited = await client.patch(url, json={"exercise_ids": new, "name": None}, headers=alice)
        assert [each["name"] for each in edited.json()["exercises"]] == exercises
    assert await mine(client, alice) == [edited.json()]

    # The exercises are not written twice.
    async with container.database.engine.connect() as connection:
        saved = await connection.scalar(select(ChartRow.settings))
    assert saved == LEFT_OPEN | {"indicators": ["volume"]}


async def test_the_order(client: httpx.AsyncClient, alice: Headers, container: Container) -> None:
    ids = [
        (await add(client, alice, "charts", name=f"{n}", indicators=["workouts"]))["id"]
        for n in range(3)
    ]

    response = await client.put(ORDER, json={"chart_ids": ids[::-1]}, headers=alice)

    assert response.status_code == 200
    assert [each["id"] for each in response.json()] == ids[::-1]
    assert await mine(client, alice) == response.json()
    for wrong in (ids[:2], [*ids, ids[0]], [*ids[:2], str(uuid4())]):
        refused = await client.put(ORDER, json={"chart_ids": wrong}, headers=alice)
        assert (refused.status_code, refused.json()["code"]) == (422, "invalid_input")
    assert (await client.delete(f"{CHARTS}/{ids[1]}", headers=alice)).status_code == 204
    assert (await client.delete(f"{CHARTS}/{ids[1]}", headers=alice)).status_code == 404
    assert [each["id"] for each in await mine(client, alice)] == [ids[2], ids[0]]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"name": "a" * 101}, "invalid_input"),
        ({"name": "\0"}, "validation_error"),
        ({"exercise_ids": []}, "nothing_to_draw"),
        ({"exercise_ids": [str(uuid4())]}, "invalid_input"),
        ({"exercise_ids": ["Bench"]}, "validation_error"),
        ({"exercise_ids": None}, "validation_error"),
        ({"muscles": ["chest", "chest"]}, "invalid_input"),
        ({"muscles": ["neck"]}, "validation_error"),
        ({"methods": ["to_failure"]}, "validation_error"),
        ({"workouts": [" "]}, "invalid_input"),
        # Inside a list or a dictionary, which PostgreSQL refuses in JSON too.
        ({"workouts": ["a\0"]}, "validation_error"),
        ({"workouts": ["\ud83d"]}, "validation_error"),
        ({"colors": {"a\0": 1}}, "validation_error"),
        ({"colors": {"\ud83d": 1}}, "validation_error"),
        ({"colors": {"all": 7}}, "invalid_input"),
        ({"colors": {"all": 10**30}}, "invalid_input"),
        ({"colors": {"all": "red"}}, "validation_error"),
        ({"indicators": []}, "validation_error"),
        ({"indicators": ["volume"] * 2}, "invalid_input"),
        ({"indicators": ["tonnage"]}, "validation_error"),
        ({"split": "day"}, "validation_error"),
        ({"form": "pie"}, "validation_error"),
        ({"by": "year"}, "validation_error"),
        ({"unit": None}, "validation_error"),
        ({"period": "2w"}, "validation_error"),
        ({"goal": 0}, "invalid_input"),
        ({"goal": 1e30}, "invalid_input"),
        ({"goal": "NaN"}, "validation_error"),
        ({"trend": "maybe"}, "validation_error"),
    ],
    ids=lambda value: ascii(value)[:60],
)
async def test_the_same_values_are_refused_when_creating_and_when_editing(
    client: httpx.AsyncClient,
    alice: Headers,
    push: dict[str, Any],
    changes: dict[str, Any],
    code: str,
) -> None:
    valid = {"exercise_ids": [push["Bench"]]}
    chart = await add(client, alice, "charts", **valid)

    # The client refuses to write half of an emoji, which JSON allows.
    body, headers = json.dumps(valid | changes), alice | {"Content-Type": "application/json"}
    adding = await client.post(CHARTS, content=body, headers=headers)
    editing = await client.patch(
        f"{CHARTS}/{chart['id']}", content=json.dumps(changes), headers=headers
    )
    drawing = await client.post(PREVIEW, content=body, headers=headers)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    if "name" in changes or code == "nothing_to_draw":
        assert drawing.status_code == 200
        assert drawing.json()["needs_choice"] is (code == "nothing_to_draw")
    else:
        assert (drawing.status_code, drawing.json()["code"]) == (422, code)
    assert await mine(client, alice) == [chart]


async def test_what_the_page_asks_for(client: httpx.AsyncClient, alice: Headers) -> None:
    for method, path, params, body in (
        ("GET", MINE, {"period": "2w"}, None),
        ("POST", CHARTS, {"period": "2w"}, {"indicators": ["volume"]}),
        ("POST", PREVIEW, {"week": "monday"}, {"indicators": ["volume"]}),
    ):
        response = await client.request(method, path, params=params, json=body, headers=alice)
        assert (response.status_code, response.json()["code"]) == (422, "validation_error")
    # As far as a date can go.
    for week in ("0001-01-01", "9999-12-31"):
        response = await client.post(
            PREVIEW, params={"week": week}, json={"indicators": ["volume"]}, headers=alice
        )
        assert (response.status_code, response.json()["week"]["has_earlier"]) == (200, False)


async def test_nobody_else_sees_or_changes_them(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers, push: dict[str, Any]
) -> None:
    await validate(client, alice, push, 1, (60, 5))
    chart = await add(client, alice, "charts", exercise_ids=[push["Bench"]])
    url, body = f"{CHARTS}/{chart['id']}", {"exercise_ids": [push["Bench"]]}

    for stranger in (bob, admin):
        assert await mine(client, stranger) == []
        for method, sent in (("PATCH", {"name": "Mine"}), ("DELETE", None)):
            response = await client.request(method, url, json=sent, headers=stranger)
            missing = await client.request(
                method, f"{CHARTS}/{uuid4()}", json=sent, headers=stranger
            )
            # As if it did not exist, whatever the role.
            assert response.status_code == missing.status_code == 404
            assert response.json() == missing.json()
            assert response.json() == {"code": "not_found", "message": "Chart not found"}
        for path in (CHARTS, PREVIEW):
            response = await client.post(path, json=body, headers=stranger)
            assert (response.status_code, response.json()["code"]) == (422, "invalid_input")
        empty = await client.post(PREVIEW, json={"indicators": ["workouts"]}, headers=stranger)
        assert (empty.json()["has_history"], empty.json()["curves"]) == (False, [])

    attempts: list[tuple[str, str, object]] = [
        ("GET", MINE, None),
        ("PUT", ORDER, {"chart_ids": []}),
        ("POST", PREVIEW, body),
        ("POST", CHARTS, body),
        ("PATCH", url, {}),
        ("DELETE", url, None),
    ]
    for method, path, each in attempts:
        response = await client.request(method, path, json=each)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")
    assert await mine(client, alice) == [chart]


async def test_the_exercise_of_someone_else_is_never_waited_for(
    client: httpx.AsyncClient, bob: Headers, container: Container, push: dict[str, Any]
) -> None:
    """A delay would tell that it exists, and two such requests could block each other."""
    bench = push["Bench"]
    sets = [{"exercise_id": bench, "sets": [{"reps": 5}]}]
    workout = await add(
        client,
        bob,
        "workouts",
        name="Pull",
        tasks=[{"method": "classic", "exercises": [{"name": "Row", "sets": [{"reps": 5}]}]}],
    )
    async with container.database.unit_of_work() as work:
        await work.exercises.lock(UUID(bench))
        for path, body in (
            (CHARTS, {"exercise_ids": [bench]}),
            (
                f"{API}/workouts/{workout['id']}/logs",
                {"done_on": str(ago(0)), "tasks": [{"method": "classic", "exercises": sets}]},
            ),
        ):
            request = client.post(path, json=body, headers=bob)
            response = await asyncio.wait_for(request, timeout=5)
            assert (response.status_code, response.json()["code"]) == (422, "invalid_input")


async def test_an_exercise_that_goes_away(
    client: httpx.AsyncClient, alice: Headers, push: dict[str, Any]
) -> None:
    curl = (await add(client, alice, "exercises", name="Curl"))["id"]
    ids = [curl, push["Dips"], push["Bench"]]
    colors = {f"{push['Dips']}:classic": 5, curl: 2}
    chart = await add(client, alice, "charts", exercise_ids=ids, colors=colors)

    async def names() -> list[str]:
        [found] = await mine(client, alice)
        assert found["id"] == chart["id"]
        return [each["name"] for each in found["exercises"]]

    # Never done, so really deleted.
    assert (await client.delete(f"{API}/exercises/{curl}", headers=alice)).status_code == 204
    assert await names() == ["Dips", "Bench"]
    url = f"{API}/exercises/{push['Dips']}/merge"
    merged = await client.post(url, json={"name": "Bench"}, headers=alice)
    assert merged.status_code == 200
    assert await names() == ["Bench"]
    [found] = await mine(client, alice)
    assert found["colors"] == {f"{push['Bench']}:classic": 5, curl: 2}


@pytest.mark.parametrize(
    ("table", "nth"),
    # The first query on the charts is the one that starts the snapshot.
    [
        ("charts", 2),
        ("chart_exercises", 1),
        ("exercises", 1),
        ("workout_logs", 1),
        ("workout_log_exercises", 1),
    ],
)
async def test_what_changes_while_it_is_read(
    client: httpx.AsyncClient,
    alice: Headers,
    container: Container,
    push: dict[str, Any],
    table: str,
    nth: int,
) -> None:
    log = await validate(client, alice, push, 1, (60, 5))
    chart = await add(client, alice, "charts", exercise_ids=[push["Bench"], push["Dips"]])

    async def change() -> None:
        for method, path, body in (
            ("DELETE", f"workout-logs/{log['id']}", None),
            ("DELETE", f"workouts/{push['id']}", None),
            ("DELETE", f"exercises/{push['Bench']}", None),
            ("PATCH", f"charts/{chart['id']}", {"indicators": ["volume"]}),
        ):
            changed = await client.request(method, f"{API}/{path}", json=body, headers=alice)
            assert changed.status_code in {200, 204}, changed.text

    left = before_reading(container, table, change, nth=nth)
    response = await mine(client, alice)

    if table == "charts":
        # Read once, whatever happens next.
        assert left
    else:
        assert not left
        # As it was when the request started, and not half of each version.
        assert response == [chart]


async def test_simultaneous_changes(client: httpx.AsyncClient, container: Container) -> None:
    for n in range(12):
        user = bearer(await register(client, f"User{n}"))
        bench, dips = [
            (await add(client, user, "exercises", name=name))["id"] for name in ("Bench", "Dips")
        ]
        body = {"exercise_ids": [bench, dips]}
        first, second = [(await add(client, user, "charts", **body))["id"] for _ in range(2)]
        attempts: list[tuple[str, str, object]] = [
            ("POST", CHARTS, body),
            ("POST", CHARTS, body),
            ("PATCH", f"{CHARTS}/{first}", {"exercise_ids": [dips, bench]}),
            ("PUT", ORDER, {"chart_ids": [second, first]}),
            ("DELETE", f"{CHARTS}/{second}", None),
            ("POST", f"{API}/exercises/{bench}/merge", {"name": "Dips"}),
            ("DELETE", f"{API}/exercises/{dips}", None),
        ]
        if n % 2:
            attempts.append(("DELETE", f"{API}/users/me", None))
        random.Random(n).shuffle(attempts)  # noqa: S311

        answers = await asyncio.gather(
            *(
                client.request(method, path, json=sent, headers=user)
                for method, path, sent in attempts
            )
        )

        # Done, or refused because another one came first.
        assert {answer.status_code for answer in answers} <= {200, 201, 204, 401, 404, 422}
        if not n % 2:
            charts = await mine(client, user)
            assert len({each["id"] for each in charts}) == len(charts)
    async with container.database.engine.connect() as connection:
        rows = await connection.execute(
            select(
                ChartRow.owner_id, func.count(), func.count(ChartRow.position.distinct())
            ).group_by(ChartRow.owner_id)
        )
        # Two charts created together never get the same place.
        assert all(count == places for _, count, places in rows)


async def test_deleting_an_account(
    client: httpx.AsyncClient, alice: Headers, container: Container, push: dict[str, Any]
) -> None:
    await add(client, alice, "charts", exercise_ids=[push["Bench"]])

    assert (await client.delete(f"{API}/users/me", headers=alice)).status_code == 204

    async with container.database.engine.connect() as connection:
        for row_type in (ChartRow, ChartExerciseRow):
            assert await connection.scalar(select(func.count()).select_from(row_type)) == 0
