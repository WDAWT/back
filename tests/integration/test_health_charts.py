"""The charts of the health entries through the API, on the real database."""

import asyncio
import random
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, insert, select

from src.adapters.sqlalchemy.models import HealthChartRow, HealthEntryRow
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
CHARTS, MINE = f"{API}/health-charts", f"{API}/users/me/health-charts"
ORDER, PREVIEW = f"{MINE}/order", f"{MINE}/preview"
LEFT_OPEN: dict[str, Any] = {
    "indicators": ["weight"],
    "form": "line",
    "by": None,
    "unit": "real",
    "period": None,
    "goal": None,
    "points": True,
    "trend": False,
    "zero": False,
    "colors": {},
}
SETTINGS: dict[str, Any] = {
    "indicators": ["weight", "sleep_duration", "pain_level"],
    "form": "bar",
    "by": "month",
    "unit": "percent",
    "period": "all",
    "goal": 68.5,
    "points": False,
    "trend": True,
    "zero": True,
    "colors": {"weight": 2, "fatigue_level": 6},
}


async def fill_in(client: httpx.AsyncClient, user: Headers, days: int, **answers: object) -> Any:
    return await add(client, user, "health-entries", period="day", starts_on=ago(days), **answers)


async def mine(client: httpx.AsyncClient, user: Headers, period: str = "12w") -> Any:
    response = await client.get(MINE, params={"period": period}, headers=user)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_chart_with_its_numbers(client: httpx.AsyncClient, alice: Headers) -> None:
    await fill_in(client, alice, 5, weight_kg=80, sleep_minutes=440)
    await fill_in(client, alice, 1, weight_kg=78.35)
    await fill_in(client, alice, 0, sleep_minutes=401, pain_level=0)
    indicators = ["pain_level", "weight", "sleep_duration", "fatigue_level"]

    chart = await add(client, alice, "health-charts", indicators=indicators, name=" Me ")

    def curve(indicator: str, *points: tuple[int, float, float | None], **of: Any) -> Any:
        found = [
            {"day": ago(days), "value": value, "change": change, "entry_period": "day"}
            for days, value, change in points
        ]
        nothing = {"average": None, "lowest": None, "highest": None}
        return {"indicator": indicator, "points": found} | nothing | of

    today = date.fromisoformat(ago(0))
    monday = today - timedelta(days=today.weekday())
    data = {
        "period": "12w",
        "starts_on": str(monday - timedelta(weeks=11)),
        "ends_on": ago(0),
        "by": "entry",
        "has_history": True,
        "curves": [
            curve(
                "weight", (5, 80, 0), (1, 78.35, -2.06), average=79.175, lowest=78.35, highest=80
            ),
            curve(
                "sleep_duration",
                *((5, 440, 0), (0, 401, -8.86)),
                **{"average": 420.5, "lowest": 401, "highest": 440},
            ),
            # 0 cannot be compared with anything.
            curve("pain_level", (0, 0, None), average=0, lowest=0, highest=0),
            curve("fatigue_level"),
        ],
    }
    assert chart == LEFT_OPEN | {
        "id": chart["id"],
        "name": "Me",
        "indicators": ["weight", "sleep_duration", "pain_level", "fatigue_level"],
        "data": data,
    }
    assert await mine(client, alice) == [chart]
    preview = await client.post(PREVIEW, json={"indicators": indicators}, headers=alice)
    assert (preview.status_code, preview.json()) == (200, data)

    # Never answered.
    other = await client.post(PREVIEW, json={"indicators": ["stress_level"]}, headers=alice)
    assert (other.json()["has_history"], other.json()["curves"]) == (False, [curve("stress_level")])


async def test_the_chart_follows_the_entries(client: httpx.AsyncClient, alice: Headers) -> None:
    entry = await fill_in(client, alice, 0, weight_kg=80)
    await add(client, alice, "health-charts")
    path = f"{API}/health-entries/{entry['id']}"

    async def shown() -> list[float]:
        [chart] = await mine(client, alice)
        return [each["value"] for each in chart["data"]["curves"][0]["points"]]

    assert await shown() == [80]
    await client.patch(path, json={"weight_kg": 72.125}, headers=alice)
    assert await shown() == [72.125]
    await client.delete(path, headers=alice)
    assert await shown() == []


async def test_the_answers_of_the_weeks(client: httpx.AsyncClient, alice: Headers) -> None:
    response = await client.patch(
        f"{API}/users/me", json={"health_frequency": "weekly"}, headers=alice
    )
    assert response.status_code == 200
    today = date.fromisoformat(ago(0))
    monday = today - timedelta(days=today.weekday())
    for weeks, weight in ((0, 70), (1, 71)):
        starts_on = str(monday - timedelta(weeks=weeks))
        body = {"period": "week", "starts_on": starts_on, "weight_kg": weight}
        await add(client, alice, "health-entries", **body)

    for by in ("entry", "week"):
        body = {"by": by, "form": "bar"}
        data = (await client.post(PREVIEW, json=body, headers=alice)).json()
        assert data["by"] == by
        [curve] = data["curves"]
        # To write "Week of" before the day. An average comes from no entry in particular.
        kind = "week" if by == "entry" else None
        assert [(p["day"], p["value"], p["entry_period"]) for p in curve["points"]] == [
            (str(monday - timedelta(weeks=1)), 71, kind),
            (str(monday), 70, kind),
        ]
        # The week that is not over only answers for the days until today.
        days = today.weekday() + 1
        assert curve["average"] == round((7 * 71 + days * 70) / (7 + days), 3)


async def test_more_charts_take_no_more_queries(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    await fill_in(client, alice, 1, weight_kg=80)
    await add(client, alice, "health-charts")
    queries = count_queries(container)

    assert len(await mine(client, alice)) == 1
    one = queries()
    for indicators in (["weight"], ["sleep_duration", "pain_level"], ["stress_level"]):
        for by in ("entry", "month"):
            await add(client, alice, "health-charts", indicators=indicators, by=by, period="all")
    await fill_in(client, alice, 2, pain_level=3)
    queries()
    assert len(await mine(client, alice)) == 7

    assert one == queries() < 10


async def test_every_setting_is_kept(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    chart = await add(client, alice, "health-charts", name="All", **SETTINGS)

    def settings(of: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in of.items() if key not in {"id", "data"}}

    expected = SETTINGS | {"name": "All"}
    assert settings(chart) == expected
    assert await mine(client, alice) == [chart]

    # What is not sent does not change, whatever else does.
    url = f"{CHARTS}/{chart['id']}"
    for field, value in (LEFT_OPEN | {"name": None}).items():
        edited = await client.patch(url, json={field: value}, headers=alice)
        assert edited.status_code == 200, edited.text
        expected |= {field: value}
        assert settings(edited.json()) == expected
    assert await mine(client, alice) == [edited.json()]

    async with container.database.engine.connect() as connection:
        saved = await connection.scalar(select(HealthChartRow.settings))
    assert saved == LEFT_OPEN


async def test_the_order(client: httpx.AsyncClient, alice: Headers) -> None:
    ids = [(await add(client, alice, "health-charts", name=f"{n}"))["id"] for n in range(3)]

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
        ({"indicators": []}, "validation_error"),
        ({"indicators": None}, "validation_error"),
        ({"indicators": ["weight"] * 2}, "invalid_input"),
        ({"indicators": ["height"]}, "validation_error"),
        (
            {
                "indicators": [
                    *("weight", "sleep_duration", "sleep_quality", "digestion_quality"),
                    *("stress_level", "pain_level", "fatigue_level"),
                ]
            },
            "validation_error",
        ),
        ({"form": "week"}, "validation_error"),
        ({"form": None}, "validation_error"),
        ({"by": "session"}, "validation_error"),
        ({"unit": None}, "validation_error"),
        ({"period": "2w"}, "validation_error"),
        ({"goal": 0}, "invalid_input"),
        ({"goal": 1e30}, "invalid_input"),
        ({"goal": "NaN"}, "validation_error"),
        ({"trend": "maybe"}, "validation_error"),
        ({"colors": {"weight": 7}}, "invalid_input"),
        ({"colors": {"weight": 10**30}}, "invalid_input"),
        ({"colors": {"weight": "red"}}, "validation_error"),
        ({"colors": {"height": 1}}, "validation_error"),
    ],
    ids=lambda value: ascii(value)[:60],
)
async def test_the_same_values_are_refused_when_creating_and_when_editing(
    client: httpx.AsyncClient, alice: Headers, changes: dict[str, Any], code: str
) -> None:
    chart = await add(client, alice, "health-charts")

    adding = await client.post(CHARTS, json=changes, headers=alice)
    editing = await client.patch(f"{CHARTS}/{chart['id']}", json=changes, headers=alice)
    drawing = await client.post(PREVIEW, json=changes, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    # A preview has no name.
    expected = 200 if "name" in changes else 422
    assert drawing.status_code == expected
    assert await mine(client, alice) == [chart]


async def test_a_period_that_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    chart = await add(client, alice, "health-charts")
    attempts: list[tuple[str, str, object]] = [
        ("GET", MINE, None),
        ("PUT", ORDER, {"chart_ids": [chart["id"]]}),
        ("POST", PREVIEW, {}),
        ("POST", CHARTS, {}),
        ("PATCH", f"{CHARTS}/{chart['id']}", {}),
    ]
    for method, path, body in attempts:
        response = await client.request(
            method, path, params={"period": "2w"}, json=body, headers=alice
        )
        assert (response.status_code, response.json()["code"]) == (422, "validation_error")


@pytest.mark.parametrize("is_shared", [True, False])
async def test_nobody_else_sees_or_changes_them(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers, is_shared: bool
) -> None:
    """Whatever the role, and even when the entries themselves are shared."""
    sharing = await client.patch(
        f"{API}/users/me", json={"health_shared": is_shared}, headers=alice
    )
    assert sharing.status_code == 200
    await fill_in(client, alice, 1, weight_kg=80)
    chart = await add(client, alice, "health-charts")
    url = f"{CHARTS}/{chart['id']}"

    for stranger in (bob, admin):
        assert await mine(client, stranger) == []
        for method, sent in (("PATCH", {"name": "Mine"}), ("DELETE", None)):
            response = await client.request(method, url, json=sent, headers=stranger)
            missing = await client.request(
                method, f"{CHARTS}/{uuid4()}", json=sent, headers=stranger
            )
            # As if it did not exist.
            assert response.status_code == missing.status_code == 404
            assert response.json() == missing.json()
            assert response.json() == {"code": "not_found", "message": "Chart not found"}
        order = await client.put(ORDER, json={"chart_ids": [chart["id"]]}, headers=stranger)
        assert (order.status_code, order.json()["code"]) == (422, "invalid_input")
        empty = await client.post(PREVIEW, json={"period": "all"}, headers=stranger)
        assert (empty.json()["has_history"], empty.json()["curves"][0]["points"]) == (False, [])

    attempts: list[tuple[str, str, object]] = [
        ("GET", MINE, None),
        ("PUT", ORDER, {"chart_ids": []}),
        ("POST", PREVIEW, {}),
        ("POST", CHARTS, {}),
        ("PATCH", url, {}),
        ("DELETE", url, None),
    ]
    for method, path, each in attempts:
        response = await client.request(method, path, json=each)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")
    assert await mine(client, alice) == [chart]


async def test_ten_years_of_entries(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    """Far more than anyone has, with as many charts as possible: the page still opens."""
    owner_id = (await client.get(f"{API}/users/me", headers=alice)).json()["id"]
    now, today = container.clock.now(), container.clock.today()
    common = {"owner_id": owner_id, "created_at": now, "updated_at": now}
    entries = [
        common
        | {
            "id": uuid4(),
            "period": "day",
            "starts_on": today - timedelta(days=n),
            "weight_kg": 70 + n % 10,
            "sleep_minutes": 400 + n % 60,
            "pain_level": n % 11,
        }
        for n in range(3650)
    ]
    indicators = ["weight", "sleep_duration", "pain_level"]
    charts = [
        common
        | {
            "id": uuid4(),
            "position": n + 1,
            "settings": {"indicators": indicators, "by": ("entry", "week", "month")[n % 3]},
        }
        for n in range(50)
    ]
    async with container.database.engine.begin() as connection:
        await connection.execute(insert(HealthEntryRow), entries)
        await connection.execute(insert(HealthChartRow), charts)

    drawn = await asyncio.wait_for(mine(client, alice, "all"), timeout=10)

    assert len(drawn) == 50
    assert [len(curve["points"]) for curve in drawn[0]["data"]["curves"]] == [3650] * 3
    refused = await client.post(CHARTS, json={}, headers=alice)
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_input")


async def test_what_changes_while_it_is_read(
    client: httpx.AsyncClient, alice: Headers, container: Container
) -> None:
    entry = await fill_in(client, alice, 1, weight_kg=80)
    chart = await add(client, alice, "health-charts")

    async def change() -> None:
        for path, body in (
            (f"health-entries/{entry['id']}", {"weight_kg": 70}),
            (f"health-charts/{chart['id']}", {"indicators": ["pain_level"]}),
        ):
            changed = await client.patch(f"{API}/{path}", json=body, headers=alice)
            assert changed.status_code == 200, changed.text

    left = before_reading(container, "health_entries", change)
    response = await mine(client, alice)

    assert not left
    # As it was when the request started, and not half of each version.
    assert response == [chart]


async def test_simultaneous_changes(client: httpx.AsyncClient, container: Container) -> None:
    for n in range(8):
        user = bearer(await register(client, f"User{n}"))
        first, second = [(await add(client, user, "health-charts"))["id"] for _ in range(2)]
        attempts: list[tuple[str, str, object]] = [
            ("POST", CHARTS, {}),
            ("POST", CHARTS, {}),
            ("PATCH", f"{CHARTS}/{first}", {"trend": True}),
            ("PUT", ORDER, {"chart_ids": [second, first]}),
            ("DELETE", f"{CHARTS}/{second}", None),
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
    async with container.database.engine.connect() as connection:
        rows = await connection.execute(
            select(
                HealthChartRow.owner_id,
                func.count(),
                func.count(HealthChartRow.position.distinct()),
            ).group_by(HealthChartRow.owner_id)
        )
        found = rows.all()
    # Two charts created together never get the same place, and those of a deleted account go.
    assert len(found) == 4
    assert all(count == places for _, count, places in found)
