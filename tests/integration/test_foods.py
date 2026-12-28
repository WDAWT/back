"""The catalogue and the foods of each user through the API, on the real database."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import httpx
import pytest

from tests.integration.helpers import GREEN_BEANS, SKYR, Headers, add, find_food

API = "/api/v1"
FOODS = f"{API}/foods"
MY_FOODS = f"{API}/users/me/foods"


async def search(client: httpx.AsyncClient, user: Headers, text: str, limit: int = 10) -> list[str]:
    params: dict[str, str | int] = {"search": text, "limit": limit}
    response = await client.get(FOODS, params=params, headers=user)
    assert response.status_code == 200, response.text
    return [food["name"] for food in response.json()]


async def test_a_food_of_the_catalogue(client: httpx.AsyncClient, alice: Headers) -> None:
    beans = await find_food(client, alice, GREEN_BEANS)

    assert beans == {
        "id": beans["id"],
        "owner_id": None,
        "name": "Haricot vert, cuit",
        "name_en": "French bean, cooked",
        "unit": "gram",
        "nutrition": {"energy_kcal": 29.4, "carbs": 3, "protein": 2, "fiber": 4, "fat": 0.17},
        # Nobody counts them.
        "piece_weight": None,
    }


@pytest.mark.parametrize(
    ("name", "weight"),
    [("Œuf dur", 50), ("Banane, chair sans peau, crue", 118), ("Radis rouge, cru", 4.5)],
)
async def test_the_foods_that_are_counted_have_a_weight(
    client: httpx.AsyncClient, alice: Headers, name: str, weight: float
) -> None:
    assert (await find_food(client, alice, name))["piece_weight"] == weight


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A plural, and words in any order.
        ("haricots", "Haricot vert, cuit"),
        ("cuits haricots verts", "Haricot vert, cuit"),
        # Neither accents nor case.
        ("POULET GRILLE", "Poulet, filet sans peau grillé/poêlé"),
        ("pates completes", "Pâtes sèches, semi-complètes, cuites, sans sel ajouté"),
        # In English.
        ("cooked rice", "Riz blanc, cuit, sans sel ajouté"),
        ("chicken breast", "Poulet, filet sans peau cru"),
        # The start of a word is enough.
        ("bana", "Banane, chair sans peau, crue"),
    ],
)
async def test_the_search_finds(
    client: httpx.AsyncClient, alice: Headers, text: str, expected: str
) -> None:
    assert expected in await search(client, alice, text, limit=100)


async def test_the_search_only_looks_at_the_start_of_the_words(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    eggs = await search(client, alice, "œuf", limit=100)

    # "bœuf" holds "œuf", but does not start with it.
    assert len(eggs) > 10
    assert all("œuf" in name.lower().replace("bœuf", "") for name in eggs)
    assert eggs == await search(client, alice, "OEUF", limit=100)

    corn = await search(client, alice, "maïs", limit=100)
    assert corn[0].startswith("Maïs")
    assert not any("maigre" in name.lower() and "maïs" not in name.lower() for name in corn)


async def test_the_names_that_start_with_the_first_word_come_first_then_the_shortest(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    names = await search(client, alice, "banane", limit=100)

    starting = [name for name in names if name.startswith("Banane")]
    assert names[: len(starting)] == starting
    assert len(starting) < len(names)
    assert starting == sorted(starting, key=len)
    assert await search(client, alice, "banane", limit=2) == names[:2]
    # In English too: "Rice bran" comes before what only holds rice.
    assert (await search(client, alice, "rice"))[0] == "Son de riz"


async def test_your_own_foods_come_first_and_nobody_else_finds_them(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    await add(client, alice, "foods", **SKYR | {"name": "Purée de cacahuète et banane"})
    await add(client, bob, "foods", **SKYR | {"name": "Banane de Bob"})

    assert (await search(client, alice, "banane"))[0] == "Purée de cacahuète et banane"
    assert (await search(client, bob, "banane"))[0] == "Banane de Bob"
    assert "Banane de Bob" not in await search(client, alice, "banane", limit=100)


@pytest.mark.parametrize("text", ["", " ", "%", "_", "'", "\\", "--", "zzzzzz", "%riz_zzz"])
async def test_a_search_that_finds_nothing(
    client: httpx.AsyncClient, alice: Headers, text: str
) -> None:
    assert await search(client, alice, text) == []


@pytest.mark.parametrize("query", ["", "search=a%00b", f"search={'a' * 101}", "search=a&limit=0"])
async def test_a_search_that_is_refused(
    client: httpx.AsyncClient, alice: Headers, query: str
) -> None:
    response = await client.get(f"{FOODS}?{query}", headers=alice)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


async def test_creating_then_reading_your_foods(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    skyr = await add(client, alice, "foods", **SKYR | {"name": " Skyr nature "})
    kefir = await add(client, alice, "foods", **SKYR | {"name": "Kéfir", "unit": "milliliter"})

    assert skyr == SKYR | {"id": skyr["id"], "owner_id": skyr["owner_id"], "name_en": None}
    assert skyr["owner_id"] == (await client.get(f"{API}/users/me", headers=alice)).json()["id"]
    # From the first added to the last, without the catalogue.
    assert (await client.get(MY_FOODS, headers=alice)).json() == [skyr, kefir]
    assert (await client.get(MY_FOODS, headers=bob)).json() == []


async def test_editing_only_changes_what_is_sent(client: httpx.AsyncClient, alice: Headers) -> None:
    skyr = await add(client, alice, "foods", **SKYR)
    nutrition = SKYR["nutrition"] | {"fiber": 0.5}  # type: ignore[operator]

    renamed = await client.patch(
        f"{FOODS}/{skyr['id']}", json={"name": "Skyr vanille"}, headers=alice
    )
    corrected = await client.patch(
        f"{FOODS}/{skyr['id']}", json={"nutrition": nutrition, "unit": "milliliter"}, headers=alice
    )

    assert renamed.json() == skyr | {"name": "Skyr vanille"}
    assert corrected.json() == renamed.json() | {"nutrition": nutrition, "unit": "milliliter"}
    assert (await client.get(MY_FOODS, headers=alice)).json() == [corrected.json()]
    assert await search(client, alice, "skyr van") == ["Skyr vanille"]
    assert "Skyr nature" not in await search(client, alice, "skyr")


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"name": None}, "validation_error"),
        ({"name": " "}, "invalid_input"),
        ({"name": "x" * 101}, "invalid_input"),
        ({"unit": "scoop"}, "validation_error"),
        ({"unit": None}, "validation_error"),
        ({"nutrition": None}, "validation_error"),
        *(({"piece_weight": wrong}, "invalid_quantity") for wrong in (0, -1, 0.0001, 1e300)),
        *(({"piece_weight": wrong}, "validation_error") for wrong in ("heavy", "NaN")),
        ({"nutrition": {"energy_kcal": 100}}, "validation_error"),
        *(
            ({"nutrition": {"energy_kcal": 1, "carbs": 1, "protein": 1, "fat": 1} | wrong}, code)
            for wrong, code in (
                ({"energy_kcal": 900.001}, "invalid_nutrition"),
                ({"energy_kcal": -1}, "invalid_nutrition"),
                ({"energy_kcal": None}, "validation_error"),
                ({"energy_kcal": "NaN"}, "validation_error"),
                ({"carbs": 101}, "invalid_nutrition"),
                ({"protein": 1e300}, "invalid_nutrition"),
                ({"fat": 0.0001}, "invalid_nutrition"),
                ({"fiber": 100.5}, "invalid_nutrition"),
            )
        ),
    ],
    ids=str,
)
async def test_the_same_values_are_refused_when_adding_and_when_editing(
    client: httpx.AsyncClient, alice: Headers, changes: dict[str, object], code: str
) -> None:
    skyr = await add(client, alice, "foods", **SKYR)

    adding = await client.post(FOODS, json=SKYR | changes, headers=alice)
    editing = await client.patch(f"{FOODS}/{skyr['id']}", json=changes, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    assert (await client.get(MY_FOODS, headers=alice)).json() == [skyr]


@pytest.mark.parametrize("zero", ["0", "0.000", "-0", "0e-99999", "0." + "0" * 20000])
async def test_zero_can_be_written_in_many_ways(
    client: httpx.AsyncClient, alice: Headers, zero: str
) -> None:
    nutrition = dict.fromkeys(("energy_kcal", "carbs", "protein", "fiber", "fat"), zero)

    water = await add(client, alice, "foods", name="Water", unit="milliliter", nutrition=nutrition)

    assert set(water["nutrition"].values()) == {0}
    assert (await client.get(MY_FOODS, headers=alice)).json() == [water]


async def test_the_weight_of_a_piece(client: httpx.AsyncClient, alice: Headers) -> None:
    egg = await add(client, alice, "foods", **SKYR | {"name": "Egg", "piece_weight": 62.5})
    path = f"{FOODS}/{egg['id']}"

    renamed = await client.patch(path, json={"name": "Egg of my hens"}, headers=alice)
    corrected = await client.patch(path, json={"piece_weight": 60}, headers=alice)
    cleared = await client.patch(path, json={"piece_weight": None}, headers=alice)

    weights = [each.json()["piece_weight"] for each in (renamed, corrected, cleared)]
    assert [egg["piece_weight"], *weights] == [62.5, 62.5, 60, None]
    # An older front end does not send it.
    without = {name: SKYR[name] for name in ("name", "unit", "nutrition")}
    assert (await add(client, alice, "foods", **without))["piece_weight"] is None


async def test_the_unit_is_locked_once_a_meal_uses_the_food(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    skyr = await add(client, alice, "foods", **SKYR)
    path = f"{FOODS}/{skyr['id']}"
    foods = [{"food_id": skyr["id"], "quantity": 150}]
    meal = await add(client, alice, "meals", name="Snack", foods=foods)

    refused = await client.patch(path, json={"unit": "milliliter"}, headers=alice)

    assert (refused.status_code, refused.json()["code"]) == (409, "food_unit_in_use")
    assert (await client.patch(path, json={"unit": "gram"}, headers=alice)).status_code == 200
    await client.delete(f"{API}/meals/{meal['id']}", headers=alice)
    changed = await client.patch(path, json={"unit": "milliliter"}, headers=alice)
    assert (changed.status_code, changed.json()["unit"]) == (200, "milliliter")


async def test_a_unit_never_changes_under_a_new_meal(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    """Whichever of the two requests comes first, the other one takes it into account."""
    for _ in range(10):
        skyr = await add(client, alice, "foods", **SKYR)
        meal, change = await asyncio.gather(
            client.post(
                f"{API}/meals",
                json={"name": "Snack", "foods": [{"food_id": skyr["id"], "quantity": 150}]},
                headers=alice,
            ),
            client.patch(f"{FOODS}/{skyr['id']}", json={"unit": "milliliter"}, headers=alice),
        )

        assert meal.status_code == 201, meal.text
        used = meal.json()["foods"][0]["food"]["unit"]
        assert (used, change.status_code) in [("gram", 409), ("milliliter", 200)]


@pytest.fixture
async def attempts(
    client: httpx.AsyncClient, alice: Headers
) -> AsyncIterator[dict[str, dict[str, Any]]]:
    """Every request that changes a food, of Alice or of the catalogue. Both are unchanged after."""
    skyr = await add(client, alice, "foods", **SKYR)
    beans = await find_food(client, alice, GREEN_BEANS)
    yield {
        f"{method} {food['name']}": {
            "method": method,
            "url": f"{FOODS}/{food['id']}",
            "json": {"name": "Hacked"} if method == "PATCH" else None,
        }
        for food in (skyr, beans)
        for method in ("PATCH", "DELETE")
    }
    assert (await client.get(MY_FOODS, headers=alice)).json() == [skyr]
    assert await find_food(client, alice, GREEN_BEANS) == beans


async def test_a_visitor_neither_reads_nor_changes_anything(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]]
) -> None:
    attempts["search"] = {"method": "GET", "url": f"{FOODS}?search=riz"}
    attempts["read"] = {"method": "GET", "url": MY_FOODS}
    attempts["add"] = {"method": "POST", "url": FOODS, "json": SKYR}

    for name, request in attempts.items():
        response = await client.request(**request)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token"), (
            name
        )


async def test_nobody_changes_the_food_of_someone_else_or_the_catalogue(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]], bob: Headers, admin: Headers
) -> None:
    for name, request in attempts.items():
        for stranger in (bob, admin):
            response = await client.request(**request, headers=stranger)
            assert (response.status_code, response.json()["code"]) == (403, "forbidden"), name


async def test_a_food_that_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    missing = f"{FOODS}/{uuid4()}"

    for response in (
        await client.patch(missing, json={"name": "Skyr"}, headers=alice),
        await client.delete(missing, headers=alice),
    ):
        assert response.status_code == 404
        assert response.json() == {"code": "not_found", "message": "Food not found"}


async def test_deleting_an_account_keeps_the_catalogue(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    await add(client, alice, "foods", **SKYR)
    kept = await add(client, bob, "foods", **SKYR)
    before = await search(client, bob, "riz", limit=100)

    assert (await client.delete(f"{API}/users/me", headers=alice)).status_code == 204

    assert (await client.get(MY_FOODS, headers=bob)).json() == [kept]
    assert await search(client, bob, "riz", limit=100) == before
