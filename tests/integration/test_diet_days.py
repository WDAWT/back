"""Diet days through the API, on the real database."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from tests.integration.helpers import SKYR, Headers, add, bearer, register

API = "/api/v1"
DAYS = f"{API}/diet-days"
MY_DAYS = f"{API}/users/me/diet-days"
ORDER = f"{MY_DAYS}/order"


def path(day: dict[str, Any]) -> str:
    return f"{DAYS}/{day['id']}"


def at(time: str, meal: dict[str, Any]) -> dict[str, Any]:
    return {"time": time, "meal_id": meal["id"]}


async def add_meal(
    client: httpx.AsyncClient, owner: Headers, name: str = "Snack", grams: int = 100
) -> Any:
    skyr = await add(client, owner, "foods", **SKYR)
    foods = [{"food_id": skyr["id"], "quantity": grams}]
    return await add(client, owner, "meals", name=name, foods=foods)


async def add_day(client: httpx.AsyncClient, owner: Headers, name: str = "Training day") -> Any:
    meals = [at("08:00", await add_meal(client, owner))]
    return await add(client, owner, "diet-days", name=name, meals=meals)


async def names(client: httpx.AsyncClient, user: Headers) -> list[str]:
    return [day["name"] for day in (await client.get(MY_DAYS, headers=user)).json()]


async def test_a_day_and_what_it_brings(client: httpx.AsyncClient, alice: Headers) -> None:
    breakfast = await add_meal(client, alice, "Breakfast", 150)
    dinner = await add_meal(client, alice, "Dinner", 200)

    day = await add(
        client,
        alice,
        "diet-days",
        name=" Training day ",
        description="Monday",
        meals=[at("20:05", dinner), at("08:00", breakfast), at("16:30", breakfast)],
    )

    assert day == {
        "id": day["id"],
        "owner_id": breakfast["owner_id"],
        "name": "Training day",
        "description": "Monday",
        "created_at": day["created_at"],
        "meals": [
            {"time": "08:00", "meal": breakfast},
            {"time": "16:30", "meal": breakfast},
            {"time": "20:05", "meal": dinner},
        ],
        "totals": {
            "energy_kcal": 310,
            "carbs": 20,
            "protein": 55,
            "fiber": 0,
            "fat": 1,
            "has_unknown_fiber": True,
        },
    }
    assert abs(datetime.now(UTC) - datetime.fromisoformat(day["created_at"])) < timedelta(minutes=1)
    # Diet days are public.
    assert (await client.get(path(day))).json() == day
    assert (await client.get(f"{API}/users/{day['owner_id']}/diet-days")).json() == [day]


async def test_editing_only_changes_what_is_sent(client: httpx.AsyncClient, alice: Headers) -> None:
    day = await add_day(client, alice)
    [snack] = day["meals"]
    lunch = await add_meal(client, alice, "Lunch")

    renamed = await client.patch(
        path(day), json={"name": "Rest day", "description": "Sunday"}, headers=alice
    )
    longer = await client.patch(
        path(day), json={"meals": [at("12:00", lunch), at("08:00", snack["meal"])]}, headers=alice
    )
    moved = await client.patch(
        path(day), json={"meals": [at("09:15", snack["meal"])], "description": None}, headers=alice
    )

    assert renamed.json() == day | {"name": "Rest day", "description": "Sunday"}
    assert longer.json()["meals"] == [snack, {"time": "12:00", "meal": lunch}]
    assert moved.json() == day | {"name": "Rest day", "meals": [snack | {"time": "09:15"}]}
    assert (await client.get(path(day))).json() == moved.json()


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"meals": []}, "empty_day"),
        ({"meals": None}, "validation_error"),
        ({"name": None}, "validation_error"),
        ({"name": ""}, "invalid_input"),
        ({"description": "x" * 2001}, "invalid_input"),
        ({"meals": [{"time": "08:00", "meal_id": str(uuid4())}]}, "invalid_input"),
        ({"meals": [{"time": "08:00", "meal_id": str(uuid4())}] * 101}, "validation_error"),
        *(
            ({"meals": [{"time": time, "meal_id": str(uuid4())}]}, "validation_error")
            for time in ("24:00", "8:00", "08:00:30", "08:00Z", "08:60", "", None, 28800)
        ),
    ],
    ids=lambda value: str(value)[:30],
)
async def test_the_same_values_are_refused_when_adding_and_when_editing(
    client: httpx.AsyncClient, alice: Headers, changes: dict[str, object], code: str
) -> None:
    day = await add_day(client, alice)
    valid = {"name": "Rest day", "meals": [at("08:00", day["meals"][0]["meal"])]}

    adding = await client.post(DAYS, json=valid | changes, headers=alice)
    editing = await client.patch(path(day), json=changes, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    assert (await client.get(MY_DAYS, headers=alice)).json() == [day]


async def test_a_day_is_made_of_your_own_meals_each_once_at_a_time(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    day = await add_day(client, alice)
    snack, of_bob = day["meals"][0]["meal"], await add_meal(client, bob)

    for meals, code in (
        ([at("08:00", snack), at("12:00", of_bob)], "invalid_input"),
        ([at("08:00", snack), at("12:00", snack), at("08:00", snack)], "repeated_meal"),
    ):
        adding = await client.post(DAYS, json={"name": "Day", "meals": meals}, headers=alice)
        editing = await client.patch(path(day), json={"meals": meals}, headers=alice)
        for response in (adding, editing):
            assert (response.status_code, response.json()["code"]) == (422, code)
    assert (await client.get(MY_DAYS, headers=alice)).json() == [day]


async def test_deleting_a_meal_removes_it_from_the_days(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    breakfast, lunch = [await add_meal(client, alice, name) for name in ("Breakfast", "Lunch")]
    meals = [at("08:00", breakfast), at("12:00", lunch), at("16:00", breakfast)]
    day = await add(client, alice, "diet-days", name="Training day", meals=meals)

    await client.delete(f"{API}/meals/{breakfast['id']}", headers=alice)
    without = (await client.get(path(day))).json()
    await client.delete(f"{API}/meals/{lunch['id']}", headers=alice)
    empty = (await client.get(path(day))).json()

    assert without["meals"] == [{"time": "12:00", "meal": lunch}]
    assert without["totals"] == lunch["totals"]
    assert (empty["meals"], empty["totals"]["energy_kcal"]) == ([], 0)


async def test_deleting_a_day_keeps_its_meals(client: httpx.AsyncClient, alice: Headers) -> None:
    day = await add_day(client, alice)

    assert (await client.delete(path(day), headers=alice)).status_code == 204

    assert (await client.get(path(day))).status_code == 404
    kept = (await client.get(f"{API}/users/me/meals", headers=alice)).json()
    assert kept == [day["meals"][0]["meal"]]


async def test_reordering(client: httpx.AsyncClient, alice: Headers, bob: Headers) -> None:
    one, two, three = [await add_day(client, alice, name) for name in ("One", "Two", "Three")]
    of_bob = await add_day(client, bob)

    response = await client.put(
        ORDER, json={"diet_day_ids": [three["id"], one["id"], two["id"]]}, headers=alice
    )

    assert (response.status_code, response.json()) == (200, [three, one, two])
    assert (await client.get(MY_DAYS, headers=alice)).json() == [three, one, two]
    # A new day comes last, even after a deletion.
    await client.delete(path(one), headers=alice)
    await add_day(client, alice, "Four")
    assert await names(client, alice) == ["Three", "Two", "Four"]

    ids = [three["id"], two["id"]]
    for wrong in ([], ids, [*ids, ids[0]], [*ids, of_bob["id"]], [*ids, str(uuid4())]):
        refused = await client.put(ORDER, json={"diet_day_ids": wrong}, headers=alice)
        assert (refused.status_code, refused.json()["code"]) == (422, "invalid_input")
    assert await names(client, alice) == ["Three", "Two", "Four"]
    assert (await client.get(MY_DAYS, headers=bob)).json() == [of_bob]


async def test_days_created_at_once_each_have_their_place(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    meals = [at("08:00", await add_meal(client, alice))]

    answers = await asyncio.gather(
        *(
            client.post(DAYS, json={"name": f"Day {n}", "meals": meals}, headers=alice)
            for n in range(8)
        )
    )

    assert [answer.status_code for answer in answers] == [201] * 8
    before = (await client.get(MY_DAYS, headers=alice)).json()
    backwards = [day["id"] for day in reversed(before)]
    # The order stays stable: no two days have the same place.
    reordered = await client.put(ORDER, json={"diet_day_ids": backwards}, headers=alice)
    assert [day["id"] for day in reordered.json()] == backwards


async def test_reordering_while_a_day_changes_never_fails(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    days = [await add_day(client, alice, name) for name in ("One", "Two", "Three")]
    ids = [day["id"] for day in days]

    for _ in range(5):
        answers = await asyncio.gather(
            client.put(ORDER, json={"diet_day_ids": ids}, headers=alice),
            client.put(ORDER, json={"diet_day_ids": ids[::-1]}, headers=alice),
            *(client.patch(path(day), json={"description": "Hi"}, headers=alice) for day in days),
        )
        assert [answer.status_code for answer in answers] == [200] * 5
    assert await names(client, alice) in (["One", "Two", "Three"], ["Three", "Two", "One"])


async def test_a_meal_deleted_while_its_day_changes(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    """Whichever request comes first, both succeed and the meal is gone."""
    kept = await add_meal(client, alice, "Kept")
    for change in ("rename", "reorder", "delete") * 10:
        meal = await add_meal(client, alice)
        meals = [at("08:00", meal), at("12:00", kept), at("16:00", meal)]
        first, second = [
            await add(client, alice, "diet-days", name=name, meals=meals) for name in ("1", "2")
        ]
        order = {"diet_day_ids": [second["id"], first["id"]]}
        requests: dict[str, dict[str, Any]] = {
            "rename": {"method": "PATCH", "url": path(first), "json": {"name": "3"}},
            "reorder": {"method": "PUT", "url": ORDER, "json": order},
            "delete": {"method": "DELETE", "url": path(first)},
        }
        answers = await asyncio.gather(
            client.request(**requests[change], headers=alice),
            client.delete(f"{API}/meals/{meal['id']}", headers=alice),
        )

        assert all(answer.is_success for answer in answers), [each.text for each in answers]
        for day in (await client.get(MY_DAYS, headers=alice)).json():
            assert [each["meal"] for each in day["meals"]] == [kept]
            await client.delete(path(day), headers=alice)


async def test_an_account_deleted_while_its_days_change(client: httpx.AsyncClient) -> None:
    for n in range(15):
        user = bearer(await register(client, f"User{n}"))
        meals = [await add_meal(client, user) for _ in range(3)]
        planned = [at(f"{hour:02}:00", meal) for hour, meal in enumerate(meals * 3)]
        days = [
            await add(client, user, "diet-days", name=name, meals=planned) for name in ("1", "2")
        ]

        deleted, *others = await asyncio.gather(
            client.delete(f"{API}/users/me", headers=user),
            client.patch(path(days[0]), json={"meals": planned[::-2]}, headers=user),
            client.delete(path(days[1]), headers=user),
            client.patch(f"{API}/meals/{meals[0]['id']}", json={"name": "New"}, headers=user),
            client.delete(f"{API}/meals/{meals[1]['id']}", headers=user),
        )

        assert deleted.status_code == 204, deleted.text
        # Done before the account was deleted, or refused after.
        assert {answer.status_code for answer in others} <= {200, 204, 401, 404, 422}


async def test_the_latest_days_of_everyone(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    days = []
    for owner, name in ((alice, "One"), (bob, "Two"), (alice, "Three"), (bob, "Four")):
        days.append(await add_day(client, owner, name))
    one, two, three, four = days
    profiles = {}
    for user in (alice, bob):
        me = (await client.get(f"{API}/users/me", headers=user)).json()
        # Nothing private, such as the email.
        profiles[me["id"]] = {key: me[key] for key in ("id", "username", "avatar_url")}

    def with_owner(*expected: dict[str, Any]) -> list[dict[str, Any]]:
        return [day | {"owner": profiles[day["owner_id"]]} for day in expected]

    async def latest(**params: str | int) -> Any:
        return (await client.get(DAYS, params=params)).json()

    assert await latest() == with_owner(four, three, two)
    assert await latest(limit=10) == with_owner(four, three, two, one)
    assert await latest(exclude_owner_id=four["owner_id"]) == with_owner(three, one)
    # Changing or reordering a day does not make it new.
    await client.patch(path(one), json={"description": "Changed"}, headers=alice)
    assert await latest(limit=1) == with_owner(four)


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=a", "exclude_owner_id=me"])
async def test_refused_filters_of_the_latest_days(client: httpx.AsyncClient, query: str) -> None:
    response = await client.get(f"{DAYS}?{query}")

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


@pytest.fixture
async def attempts(
    client: httpx.AsyncClient, alice: Headers
) -> AsyncIterator[dict[str, dict[str, Any]]]:
    """Every request that changes a day of Alice, which is unchanged at the end."""
    day = await add_day(client, alice)
    yield {
        "edit": {"method": "PATCH", "url": path(day), "json": {"name": "Hacked"}},
        "empty": {"method": "PATCH", "url": path(day), "json": {"meals": []}},
        "delete": {"method": "DELETE", "url": path(day)},
    }
    assert (await client.get(path(day))).json() == day


async def test_a_visitor_changes_nothing(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]]
) -> None:
    attempts["add"] = {"method": "POST", "url": DAYS, "json": {"name": "Day"}}
    attempts["reorder"] = {"method": "PUT", "url": ORDER, "json": {"diet_day_ids": []}}
    attempts["read their own"] = {"method": "GET", "url": MY_DAYS}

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

    day = await add_day(client, alice)
    assert (await client.delete(path(day), headers=admin)).status_code == 204
    assert (await client.get(path(day))).status_code == 404


async def test_what_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    missing = f"{DAYS}/{uuid4()}"

    for response in (
        await client.get(missing),
        await client.patch(missing, json={"name": "Day"}, headers=alice),
        await client.delete(missing, headers=alice),
    ):
        assert response.status_code == 404
        assert response.json() == {"code": "not_found", "message": "Diet day not found"}
    unknown_user = await client.get(f"{API}/users/{uuid4()}/diet-days")
    assert unknown_user.status_code == 404
    assert unknown_user.json()["message"] == "User not found"


async def test_the_profiles_count_what_their_user_shares(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    carol = bearer(await register(client, "Carol"))
    counts = ("supplements_count", "meals_count", "diet_days_count")
    for name in ("One", "Two"):
        day = await add_day(client, alice, name)
    await client.delete(path(day), headers=alice)

    for headers, expected in ((alice, [0, 2, 1]), (carol, [0, 0, 0])):
        me = (await client.get(f"{API}/users/me", headers=headers)).json()
        public = (await client.get(f"{API}/users/{me['id']}")).json()
        [listed] = [
            user
            for user in (await client.get(f"{API}/users")).json()["items"]
            if user["id"] == me["id"]
        ]
        for profile in (me, public, listed):
            assert [profile[count] for count in counts] == expected
