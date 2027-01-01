"""Meals through the API, on the real database."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import httpx
import pytest

from tests.integration.helpers import (
    CHICKEN,
    GREEN_BEANS,
    MAGNESIUM,
    RICE,
    SKYR,
    Headers,
    a_photo,
    add,
    add_supplement,
    ago,
    buy,
    find_food,
)

API = "/api/v1"
MEALS = f"{API}/meals"
MY_MEALS = f"{API}/users/me/meals"
WHEY = {
    "name": "Whey",
    "dose_amount": 1,
    "dose_unit": "scoop",
    "intakes_per_day": 1,
    "nutrition": {"energy_kcal": 113, "carbs": 1.5, "protein": 24, "fiber": None, "fat": 1.2},
}


def path(meal: dict[str, Any]) -> str:
    return f"{MEALS}/{meal['id']}"


def eat(food: dict[str, Any], quantity: float = 100) -> dict[str, Any]:
    return {"food_id": food["id"], "quantity": quantity}


def take(supplement: dict[str, Any], quantity: float = 1) -> dict[str, Any]:
    return {"supplement_id": supplement["id"], "quantity": quantity}


async def add_lunch(client: httpx.AsyncClient, owner: Headers) -> Any:
    amounts = ((RICE, 200), (CHICKEN, 150), (GREEN_BEANS, 350))
    foods = [eat(await find_food(client, owner, name), quantity) for name, quantity in amounts]
    return await add(client, owner, "meals", name="Lunch", description="Steam it.", foods=foods)


async def test_a_meal_and_what_it_brings(client: httpx.AsyncClient, alice: Headers) -> None:
    """The example the maintainer approved: 629 kcal, 77 g, 60 g, 17 g and 4.7 g."""
    lunch = await add_lunch(client, alice)
    me = (await client.get(f"{API}/users/me", headers=alice)).json()

    assert lunch == {
        "id": lunch["id"],
        "owner_id": me["id"],
        "name": "Lunch",
        "description": "Steam it.",
        "foods": [
            {"quantity": quantity, "pieces": None, "food": await find_food(client, alice, name)}
            for name, quantity in ((RICE, 200), (CHICKEN, 150), (GREEN_BEANS, 350))
        ],
        "supplements": [],
        "totals": {
            "energy_kcal": 628.9,
            "carbs": 76.9,
            "protein": 60.27,
            "fiber": 16.8,
            "fat": 4.695,
            "has_unknown_fiber": False,
        },
    }
    # Meals are public.
    assert (await client.get(path(lunch))).json() == lunch
    assert (await client.get(f"{API}/users/{me['id']}/meals")).json() == [lunch]


async def test_foods_that_are_counted(client: httpx.AsyncClient, alice: Headers) -> None:
    """Three eggs of 50 g: 150 g, and what they bring as if they had been weighed."""
    egg = await find_food(client, alice, "Œuf dur")
    rice = await find_food(client, alice, RICE)
    three = eat(egg, 3 * egg["piece_weight"]) | {"pieces": 3}

    eggs = await add(client, alice, "meals", name="Eggs", foods=[three, eat(rice, 100)])
    weighed = await add(client, alice, "meals", name="Weighed", foods=[eat(egg, 150), eat(rice)])

    assert eggs["foods"] == [
        {"quantity": 150, "pieces": 3, "food": egg},
        {"quantity": 100, "pieces": None, "food": rice},
    ]
    assert eggs["totals"] == weighed["totals"]
    assert (await client.get(path(eggs))).json() == eggs

    # Half an egg more, then weighed.
    more = eat(egg, 175) | {"pieces": 3.5}
    edited = await client.patch(path(eggs), json={"foods": [more]}, headers=alice)
    back = await client.patch(path(eggs), json={"foods": [eat(egg, 175)]}, headers=alice)

    assert edited.json()["foods"] == [{"quantity": 175, "pieces": 3.5, "food": egg}]
    assert back.json()["foods"] == [{"quantity": 175, "pieces": None, "food": egg}]


async def test_a_supplement_in_a_meal(client: httpx.AsyncClient, alice: Headers) -> None:
    whey, magnesium = [await add_supplement(client, alice, **body) for body in (WHEY, MAGNESIUM)]
    photo = await client.put(
        f"{API}/supplements/{whey['id']}/image", content=a_photo(), headers=alice
    )

    shake = await add(
        client, alice, "meals", name="Shake", supplements=[take(magnesium, 2), take(whey, 2)]
    )

    # Neither the doses nor the stock: they are private.
    assert shake["supplements"] == [
        {
            "quantity": 2,
            "supplement": {
                "id": magnesium["id"],
                "name": "Magnesium",
                "image_url": magnesium["image_url"],
                "dose_unit": "capsule",
                "nutrition": None,
            },
        },
        {
            "quantity": 2,
            "supplement": {
                "id": whey["id"],
                "name": "Whey",
                "image_url": photo.json()["url"],
                "dose_unit": "scoop",
                "nutrition": WHEY["nutrition"],
            },
        },
    ]
    assert shake["totals"] == {
        "energy_kcal": 226,
        "carbs": 3,
        "protein": 48,
        "fiber": 0,
        "fat": 2.4,
        "has_unknown_fiber": True,
    }


async def test_a_supplement_in_grams_counts_for_100_g(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    oats = await add_supplement(client, alice, **WHEY | {"dose_unit": "gram", "dose_amount": 30})

    meal = await add(client, alice, "meals", name="Shake", supplements=[take(oats, 30)])

    assert meal["totals"]["energy_kcal"] == 33.9
    assert meal["totals"]["protein"] == 7.2


async def test_correcting_a_food_or_a_supplement_corrects_the_meals(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    skyr = await add(client, alice, "foods", **SKYR)
    whey = await add_supplement(client, alice, **WHEY)
    body = {"foods": [eat(skyr, 200)], "supplements": [take(whey, 2)]}
    meals = [await add(client, alice, "meals", name=name, **body) for name in ("One", "Two")]
    assert [meal["totals"]["energy_kcal"] for meal in meals] == [350, 350]

    nutrition = {"energy_kcal": 60, "carbs": 4, "protein": 10, "fiber": 0, "fat": 0.2}
    await client.patch(f"{API}/foods/{skyr['id']}", json={"nutrition": nutrition}, headers=alice)
    await client.patch(f"{API}/supplements/{whey['id']}", json={"nutrition": None}, headers=alice)

    for meal in (await client.get(MY_MEALS, headers=alice)).json():
        assert meal["totals"] == {
            "energy_kcal": 120,
            "carbs": 8,
            "protein": 20,
            "fiber": 0,
            "fat": 0.4,
            "has_unknown_fiber": False,
        }


async def test_creating_a_meal_does_not_touch_the_stock(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    magnesium = await add_supplement(client, alice)
    await buy(client, alice, magnesium, ago(1))
    before = (await client.get(f"{API}/users/me/supplements", headers=alice)).json()

    await add(client, alice, "meals", name="Bedtime", supplements=[take(magnesium, 2)])

    assert (await client.get(f"{API}/users/me/supplements", headers=alice)).json() == before


async def test_editing_only_changes_what_is_sent(client: httpx.AsyncClient, alice: Headers) -> None:
    lunch = await add_lunch(client, alice)
    whey = await add_supplement(client, alice, **WHEY)
    chicken, rice = lunch["foods"][1], lunch["foods"][0]

    renamed = await client.patch(
        path(lunch), json={"name": "Dinner", "description": None}, headers=alice
    )
    with_whey = await client.patch(path(lunch), json={"supplements": [take(whey)]}, headers=alice)
    # Another order, another quantity and one food less.
    swapped = await client.patch(
        path(lunch),
        json={"foods": [eat(chicken["food"], 120.5), eat(rice["food"], 200)], "supplements": []},
        headers=alice,
    )

    assert renamed.json() == lunch | {"name": "Dinner", "description": None}
    assert with_whey.json()["foods"] == lunch["foods"]
    assert with_whey.json()["totals"]["energy_kcal"] == 741.9
    assert swapped.json()["foods"] == [chicken | {"quantity": 120.5}, rice]
    assert swapped.json()["supplements"] == []
    assert (await client.get(path(lunch))).json() == swapped.json()


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"foods": []}, "empty_meal"),
        ({"foods": None}, "validation_error"),
        ({"name": None}, "validation_error"),
        ({"name": " "}, "invalid_input"),
        ({"description": "x" * 2001}, "invalid_input"),
        ({"foods": [{"food_id": str(uuid4()), "quantity": 1}]}, "invalid_input"),
        ({"foods": [{"food_id": "rice", "quantity": 1}]}, "validation_error"),
        ({"foods": [{"food_id": str(uuid4()), "quantity": 1}] * 101}, "validation_error"),
        ({"supplements": [{"supplement_id": str(uuid4()), "quantity": 1}]}, "invalid_input"),
    ],
    ids=lambda value: str(value)[:40],
)
async def test_the_same_values_are_refused_when_adding_and_when_editing(
    client: httpx.AsyncClient, alice: Headers, changes: dict[str, object], code: str
) -> None:
    lunch = await add_lunch(client, alice)
    valid = {"name": "Lunch", "foods": [eat(each["food"]) for each in lunch["foods"]]}

    adding = await client.post(MEALS, json=valid | changes, headers=alice)
    editing = await client.patch(path(lunch), json=changes, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    assert (await client.get(MY_MEALS, headers=alice)).json() == [lunch]


@pytest.mark.parametrize(
    ("quantity", "code"),
    [
        *((wrong, "invalid_quantity") for wrong in (0, -1, 0.0001, 10_000_000, 1e300)),
        *((wrong, "invalid_quantity") for wrong in ("1e-99999", "1E+1000000", "-1E+1000000")),
        *((wrong, "validation_error") for wrong in (None, "a lot", "NaN", "Infinity")),
    ],
)
async def test_refused_quantities(
    client: httpx.AsyncClient, alice: Headers, quantity: object, code: str
) -> None:
    skyr = await add(client, alice, "foods", **SKYR)
    whey = await add_supplement(client, alice, **WHEY)

    for body in (
        {"foods": [{"food_id": skyr["id"], "quantity": quantity}]},
        {"supplements": [{"supplement_id": whey["id"], "quantity": quantity}]},
    ):
        response = await client.post(MEALS, json={"name": "Lunch"} | body, headers=alice)
        assert (response.status_code, response.json()["code"]) == (422, code)
    assert (await client.get(MY_MEALS, headers=alice)).json() == []


@pytest.mark.parametrize(
    ("pieces", "code"),
    [
        *((wrong, "invalid_quantity") for wrong in (0, -1, 0.0001, 10_000_000)),
        *((wrong, "validation_error") for wrong in ("some", "NaN")),
    ],
)
async def test_refused_numbers_of_pieces(
    client: httpx.AsyncClient, alice: Headers, pieces: object, code: str
) -> None:
    skyr = await add(client, alice, "foods", **SKYR)
    foods = [eat(skyr) | {"pieces": pieces}]

    response = await client.post(MEALS, json={"name": "Snack", "foods": foods}, headers=alice)

    assert (response.status_code, response.json()["code"]) == (422, code)


async def test_a_meal_is_made_of_your_own_foods_and_supplements(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    food_of_bob = await add(client, bob, "foods", **SKYR)
    supplement_of_bob = await add_supplement(client, bob)
    skyr = await add(client, alice, "foods", **SKYR)
    meal = await add(client, alice, "meals", name="Snack", foods=[eat(skyr)])

    for wrong in (
        {"foods": [eat(skyr), eat(food_of_bob)]},
        {"foods": [eat(skyr), eat(skyr, 50)]},
        {"supplements": [take(supplement_of_bob)]},
    ):
        adding = await client.post(MEALS, json={"name": "Lunch"} | wrong, headers=alice)
        editing = await client.patch(path(meal), json=wrong, headers=alice)
        for response in (adding, editing):
            assert (response.status_code, response.json()["code"]) == (422, "invalid_input")
    assert (await client.get(MY_MEALS, headers=alice)).json() == [meal]


async def test_deleting_what_a_meal_is_made_of(client: httpx.AsyncClient, alice: Headers) -> None:
    skyr, kefir = [
        await add(client, alice, "foods", **SKYR | {"name": name}) for name in ("Skyr", "Kéfir")
    ]
    whey = await add_supplement(client, alice, **WHEY)
    meal = await add(
        client,
        alice,
        "meals",
        name="Snack",
        foods=[eat(skyr), eat(kefir)],
        supplements=[take(whey)],
    )

    await client.delete(f"{API}/foods/{skyr['id']}", headers=alice)
    await client.delete(f"{API}/supplements/{whey['id']}", headers=alice)
    without = (await client.get(path(meal))).json()
    await client.delete(f"{API}/foods/{kefir['id']}", headers=alice)
    empty = (await client.get(path(meal))).json()

    assert [each["food"]["name"] for each in without["foods"]] == ["Kéfir"]
    assert (without["supplements"], without["totals"]["energy_kcal"]) == ([], 62)
    assert (empty["foods"], empty["totals"]["energy_kcal"]) == ([], 0)
    # It can be renamed, but not saved again without any food.
    renamed = await client.patch(path(meal), json={"name": "Snack 2"}, headers=alice)
    emptied = await client.patch(path(meal), json={"foods": []}, headers=alice)
    assert (renamed.status_code, emptied.status_code) == (200, 422)


async def test_a_food_or_a_supplement_deleted_while_its_meal_changes(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    """Whichever request comes first, both succeed and the meal only keeps the rest."""
    kept = await add(client, alice, "foods", **SKYR)
    for deleted in ("foods", "supplements") * 15:
        food = await add(client, alice, "foods", **SKYR)
        whey = await add_supplement(client, alice, **WHEY)
        body = {"foods": [eat(food), eat(kept)], "supplements": [take(whey)]}
        meal = await add(client, alice, "meals", name="Snack", **body)

        answers = await asyncio.gather(
            client.patch(path(meal), json={"name": "Dinner"}, headers=alice),
            client.delete(
                f"{API}/{deleted}/{(food if deleted == 'foods' else whey)['id']}", headers=alice
            ),
        )

        assert [answer.status_code for answer in answers] == [200, 204], answers[0].text
        saved = (await client.get(path(meal))).json()
        expected = {"name": "Dinner", "foods": meal["foods"], "supplements": meal["supplements"]}
        expected |= {"foods": meal["foods"][1:]} if deleted == "foods" else {"supplements": []}
        assert {key: saved[key] for key in expected} == expected


async def test_two_changes_at_once_leave_a_meal_with_something(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    """Each one alone is fine. Together they would empty the meal: the second one is refused."""
    skyr = await add(client, alice, "foods", **SKYR)
    whey = await add_supplement(client, alice, **WHEY)
    for _ in range(10):
        meal = await add(
            client, alice, "meals", name="Snack", foods=[eat(skyr)], supplements=[take(whey)]
        )

        answers = await asyncio.gather(
            client.patch(path(meal), json={"foods": []}, headers=alice),
            client.patch(path(meal), json={"supplements": []}, headers=alice),
        )

        assert sorted(answer.status_code for answer in answers) == [200, 422]
        saved = (await client.get(path(meal))).json()
        assert len(saved["foods"]) + len(saved["supplements"]) == 1


async def test_changes_of_the_same_foods_at_once_never_fail(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    """The foods are always locked in the same order, whatever the order of the meal."""
    first, second = [await add(client, alice, "foods", **SKYR) for _ in range(2)]
    meals = [
        await add(client, alice, "meals", name="Snack", foods=[eat(first), eat(second)])
        for _ in range(2)
    ]

    for _ in range(5):
        answers = await asyncio.gather(
            client.patch(path(meals[0]), json={"foods": [eat(first), eat(second)]}, headers=alice),
            client.patch(path(meals[1]), json={"foods": [eat(second), eat(first)]}, headers=alice),
            client.patch(path(meals[0]), json={"foods": [eat(second), eat(first)]}, headers=alice),
            *(
                client.patch(f"{API}/foods/{food['id']}", json={"name": "Skyr"}, headers=alice)
                for food in (second, first)
            ),
        )
        assert [answer.status_code for answer in answers] == [200] * 5


@pytest.fixture
async def attempts(
    client: httpx.AsyncClient, alice: Headers
) -> AsyncIterator[dict[str, dict[str, Any]]]:
    """Every request that changes a meal of Alice, which is unchanged at the end."""
    lunch = await add_lunch(client, alice)
    yield {
        "edit": {"method": "PATCH", "url": path(lunch), "json": {"name": "Hacked"}},
        "empty": {"method": "PATCH", "url": path(lunch), "json": {"foods": []}},
        "delete": {"method": "DELETE", "url": path(lunch)},
    }
    assert (await client.get(path(lunch))).json() == lunch


async def test_a_visitor_changes_nothing(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]]
) -> None:
    attempts["add"] = {"method": "POST", "url": MEALS, "json": {"name": "Lunch"}}
    attempts["read their own"] = {"method": "GET", "url": MY_MEALS}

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

    lunch = await add_lunch(client, alice)
    assert (await client.delete(path(lunch), headers=admin)).status_code == 204
    assert (await client.get(path(lunch))).status_code == 404


async def test_what_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    missing = f"{MEALS}/{uuid4()}"

    for response in (
        await client.get(missing),
        await client.patch(missing, json={"name": "Lunch"}, headers=alice),
        await client.delete(missing, headers=alice),
    ):
        assert response.status_code == 404
        assert response.json() == {"code": "not_found", "message": "Meal not found"}
    unknown_user = await client.get(f"{API}/users/{uuid4()}/meals")
    assert unknown_user.status_code == 404
    assert unknown_user.json()["message"] == "User not found"
