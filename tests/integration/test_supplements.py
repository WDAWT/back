"""Supplements through the API, on the real database and the real storage."""

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import text

from src.adapters.system_clock import SystemClock
from src.container import Container
from src.domain.exceptions import NotFoundError
from src.domain.model.image import MAX_FILE_BYTES
from src.domain.model.supplement import DoseUnit
from tests.integration.helpers import (
    MAGNESIUM,
    Headers,
    a_photo,
    add_supplement,
    is_gone,
    register,
)

API = "/api/v1"
WEEK = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
COMPLETE = MAGNESIUM | {
    "weekdays": ["monday", "wednesday", "saturday"],
    "description": "Bisglycinate.\nFor the muscles.",
    "purchase_url": "https://example.com/magnesium",
    "affiliate_code": "ALICE10",
    "strength": "400 mg par gélule",
    "timing": "au réveil et au coucher",
    "nutrition": {"energy_kcal": 4.5, "carbs": 1, "protein": 0.125, "fiber": None, "fat": 0},
}


def path(supplement: dict[str, Any]) -> str:
    return f"{API}/supplements/{supplement['id']}"


async def doses(
    container: Container, supplement: dict[str, Any]
) -> list[tuple[int, float, list[str]]]:
    """How many days ago each dose started, its amount and its days."""
    async with container.database.engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT (now() AT TIME ZONE 'Europe/Paris')::date - starts_on,"
                " dose_amount::float, weekdays, days_per_week"
                " FROM doses WHERE supplement_id = :id ORDER BY starts_on"
            ),
            {"id": supplement["id"]},
        )
        found = rows.all()
    # For v0.7, which reads their number only.
    assert all(len(row.weekdays) == row.days_per_week for row in found)
    return [(row[0], row[1], row[2]) for row in found]


async def test_a_visitor_reads_a_program_and_a_supplement(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    created = await add_supplement(client, alice, **COMPLETE)
    await client.put(f"{path(created)}/image", content=a_photo(), headers=alice)

    supplement = (await client.get(path(created))).json()
    program = await client.get(f"{API}/users/{created['owner_id']}/supplements")

    # Everything a visitor can see, and nothing else: no restock, no stock, no reminder.
    assert supplement == COMPLETE | {
        "days_per_week": 3,
        "id": created["id"],
        "owner_id": created["owner_id"],
        "image_url": supplement["image_url"],
        "image_source": "photo",
        "default_image": None,
    }
    assert supplement["image_url"].endswith(".webp")
    assert program.status_code == 200
    assert program.json() == [supplement]


async def test_only_the_name_and_the_dose_are_required(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    created = await add_supplement(client, alice)

    assert created == MAGNESIUM | {
        "id": created["id"],
        "owner_id": created["owner_id"],
        "weekdays": WEEK,
        "days_per_week": 7,
        "description": None,
        "image_url": created["image_url"],
        "image_source": "automatic",
        "default_image": None,
        "purchase_url": None,
        "affiliate_code": None,
        "strength": None,
        "timing": None,
        "nutrition": None,
    }


async def test_a_program_goes_from_the_first_added_to_the_last(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    names = ["Zinc", "Creatine", "Magnesium"]
    created = [await add_supplement(client, alice, name=name) for name in names]
    await add_supplement(client, bob, name="Whey")
    await client.patch(path(created[0]), json={"timing": "at noon"}, headers=alice)

    program = await client.get(f"{API}/users/{created[0]['owner_id']}/supplements")

    assert [supplement["name"] for supplement in program.json()] == names


async def test_an_empty_program_is_not_an_error_but_an_unknown_user_is(
    client: httpx.AsyncClient, container: Container
) -> None:
    alice = await container.auth.authenticate((await register(client))["access_token"])

    empty = await client.get(f"{API}/users/{alice.id}/supplements")
    unknown = await client.get(f"{API}/users/{uuid4()}/supplements")

    assert (empty.status_code, empty.json()) == (200, [])
    assert (unknown.status_code, unknown.json()["message"]) == (404, "User not found")


@pytest.mark.parametrize("amount", [0.001, 0.1, 2.5, 9999999.999, "1.25"])
async def test_a_dose_keeps_its_exact_value(
    client: httpx.AsyncClient, alice: Headers, amount: float | str
) -> None:
    created = await add_supplement(client, alice, dose_amount=amount)

    assert (await client.get(path(created))).json()["dose_amount"] == float(amount)


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"name": None}, "validation_error"),
        ({"name": " "}, "invalid_input"),
        ({"name": "x" * 101}, "invalid_input"),
        ({"name": "x\0"}, "validation_error"),
        ({"dose_amount": None}, "validation_error"),
        ({"dose_amount": 0}, "invalid_dose"),
        ({"dose_amount": 0.0001}, "invalid_dose"),
        ({"dose_amount": 1e300}, "invalid_dose"),
        ({"dose_amount": "NaN"}, "validation_error"),
        ({"dose_amount": "sNaN"}, "validation_error"),
        ({"dose_amount": "Infinity"}, "validation_error"),
        ({"dose_unit": "pill"}, "validation_error"),
        ({"intakes_per_day": 0}, "invalid_dose"),
        ({"intakes_per_day": 40000}, "invalid_dose"),
        ({"intakes_per_day": 1.5}, "validation_error"),
        ({"weekdays": []}, "invalid_dose"),
        ({"weekdays": ["monday", "someday"]}, "validation_error"),
        ({"weekdays": None}, "validation_error"),
        # What the front end v0.7 sends.
        ({"days_per_week": 0}, "invalid_dose"),
        ({"days_per_week": 8}, "invalid_dose"),
        ({"days_per_week": None}, "validation_error"),
        ({"purchase_url": "javascript:alert(1)"}, "invalid_purchase_url"),
    ],
    ids=str,
)
async def test_the_same_values_are_refused_when_adding_and_when_editing(
    client: httpx.AsyncClient, alice: Headers, changes: dict[str, object], code: str
) -> None:
    created = await add_supplement(client, alice)

    adding = await client.post(f"{API}/supplements", json=MAGNESIUM | changes, headers=alice)
    editing = await client.patch(path(created), json=changes, headers=alice)

    assert [(r.status_code, r.json()["code"]) for r in (adding, editing)] == [(422, code)] * 2
    program = await client.get(f"{API}/users/{created['owner_id']}/supplements")
    assert program.json() == [created]


@pytest.mark.parametrize("missing", list(MAGNESIUM))
async def test_a_required_field_is_missing(
    client: httpx.AsyncClient, alice: Headers, missing: str
) -> None:
    body = {name: value for name, value in MAGNESIUM.items() if name != missing}

    response = await client.post(f"{API}/supplements", json=body, headers=alice)

    assert response.status_code == 422
    assert missing in response.json()["message"]


async def test_editing_tells_a_missing_field_from_a_cleared_one(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    created = await add_supplement(client, alice, **COMPLETE)

    response = await client.patch(
        path(created), json={"name": "Zinc", "purchase_url": None}, headers=alice
    )

    assert response.status_code == 200
    # Its image follows its name.
    image = {"image_url": response.json()["image_url"]}
    assert response.json() == created | {"name": "Zinc", "purchase_url": None} | image
    assert (await client.get(path(created))).json() == response.json()


async def test_a_new_dose_keeps_the_history_until_the_unit_changes(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    created = await add_supplement(client, alice)
    async with container.database.engine.begin() as connection:
        await connection.execute(text("UPDATE doses SET starts_on = starts_on - 10"))

    await client.patch(path(created), json={"dose_amount": 3}, headers=alice)
    days = ["sunday", "tuesday", "sunday"]
    await client.patch(path(created), json={"dose_amount": 4, "weekdays": days}, headers=alice)
    await client.patch(path(created), json={"timing": "at noon"}, headers=alice)

    # In the order of the week, each one once.
    days = ["tuesday", "sunday"]
    assert await doses(container, created) == [(10, 2, WEEK), (0, 4, days)]
    edited = (await client.get(path(created))).json()
    dose = {"dose_amount": 4, "weekdays": days, "days_per_week": 2}
    assert edited == created | {"timing": "at noon"} | dose

    await client.patch(path(created), json={"dose_unit": "gram"}, headers=alice)

    assert await doses(container, created) == [(0, 4, days)]


async def test_the_front_end_of_the_previous_version(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    """It only knows how many days there are, until it is replaced."""
    created = await add_supplement(client, alice, days_per_week=5)
    assert (created["weekdays"], created["days_per_week"]) == (WEEK[:5], 5)

    async def edited(**changes: object) -> tuple[list[str], int]:
        response = await client.patch(path(created), json=changes, headers=alice)
        assert response.status_code == 200, response.text
        return response.json()["weekdays"], response.json()["days_per_week"]

    assert await edited(days_per_week=2) == (WEEK[:2], 2)
    # The days win, and stay when something else changes.
    assert await edited(weekdays=["friday"], days_per_week=3) == (["friday"], 1)
    assert await edited(dose_amount=5) == (["friday"], 1)


async def test_the_doses_written_by_the_previous_version(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    """During the deployment, v0.7 writes the number of days, and nothing of the days."""
    created = await add_supplement(client, alice, weekdays=["tuesday", "friday"])
    async with container.database.engine.begin() as connection:
        # A new dose, then a change of the one of today.
        await connection.execute(
            text(
                "INSERT INTO doses"
                " (supplement_id, starts_on, dose_amount, intakes_per_day, days_per_week)"
                " SELECT supplement_id, starts_on - 10, 1, 1, 4 FROM doses"
            )
        )
        await connection.execute(
            text("UPDATE doses SET days_per_week = 3 WHERE cardinality(weekdays) = 2")
        )

    read = (await client.get(path(created))).json()
    assert read == created | {"weekdays": WEEK[:3], "days_per_week": 3}
    # The next change writes all of them again.
    await client.patch(path(created), json={"dose_amount": 6}, headers=alice)
    assert await doses(container, created) == [(10, 1, WEEK[:4]), (0, 6, WEEK[:3])]


async def test_a_simultaneous_change_waits_then_starts_from_the_new_dose(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    created = await add_supplement(client, alice)
    async with container.database.engine.begin() as connection:
        await connection.execute(text("UPDATE doses SET starts_on = starts_on - 10"))

    async with container.database.unit_of_work() as work:
        supplement = await work.supplements.lock(UUID(created["id"]))
        second = asyncio.create_task(
            client.patch(path(created), json={"weekdays": ["friday"]}, headers=alice)
        )
        await asyncio.sleep(0.3)
        assert not second.done()
        today = SystemClock().today()
        await work.supplements.update(supplement.edited({"dose_amount": Decimal(5)}, today))
        await work.commit()

    dose = {"dose_amount": 5, "weekdays": ["friday"], "days_per_week": 1}
    assert (await second).json() == created | dose
    assert await doses(container, created) == [(10, 2, WEEK), (0, 5, ["friday"])]


async def test_the_image_is_public_until_it_is_replaced_or_removed(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient, alice: Headers
) -> None:
    created = await add_supplement(client, alice)
    urls = []
    for _ in range(2):
        response = await client.put(f"{path(created)}/image", content=a_photo(), headers=alice)
        assert response.status_code == 200
        urls.append(response.json()["url"])

    assert is_gone(await anonymous.get(urls[0]))
    image = await anonymous.get(urls[1])
    assert (image.status_code, image.headers["content-type"]) == (200, "image/webp")
    assert (await client.get(path(created))).json()["image_url"] == urls[1]

    for _ in range(2):
        response = await client.delete(f"{path(created)}/image", headers=alice)
        assert response.status_code == 204

    assert is_gone(await anonymous.get(urls[1]))
    assert (await client.get(path(created))).json() == created


async def test_a_file_that_is_not_an_image_is_refused(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    created = await add_supplement(client, alice)

    response = await client.put(f"{path(created)}/image", content=b"text", headers=alice)

    assert (response.status_code, response.json()["code"]) == (422, "invalid_image")
    assert (await client.get(path(created))).json() == created


async def test_the_nutrition_of_a_supplement(client: httpx.AsyncClient, alice: Headers) -> None:
    created = await add_supplement(client, alice)
    nutrition = {"energy_kcal": 113, "carbs": 1.5, "protein": 24, "fiber": None, "fat": 1.2}

    async def edit(**changes: object) -> httpx.Response:
        return await client.patch(path(created), json=changes, headers=alice)

    assert (await edit(nutrition=nutrition)).json() == created | {"nutrition": nutrition}
    for wrong, code in (
        ({"energy_kcal": 113}, "validation_error"),
        (nutrition | {"protein": None}, "validation_error"),
        (nutrition | {"protein": -1}, "invalid_nutrition"),
        (nutrition | {"fat": 0.0001}, "invalid_nutrition"),
    ):
        adding = await client.post(
            f"{API}/supplements", json=MAGNESIUM | {"nutrition": wrong}, headers=alice
        )
        for response in (adding, await edit(nutrition=wrong)):
            assert (response.status_code, response.json()["code"]) == (422, code)
    assert (await client.get(path(created))).json() == created | {"nutrition": nutrition}

    # Another unit erases the values, or takes the new ones.
    assert (await edit(dose_unit="sachet")).json()["nutrition"] is None
    changed = await edit(dose_unit="scoop", nutrition=nutrition)
    assert changed.json()["nutrition"] == nutrition
    assert (await edit(nutrition=None)).json()["nutrition"] is None


async def test_the_unit_is_locked_once_a_meal_uses_the_supplement(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    created = await add_supplement(client, alice)
    supplements = [{"supplement_id": created["id"], "quantity": 2}]
    meal = await client.post(
        f"{API}/meals", json={"name": "Bedtime", "supplements": supplements}, headers=alice
    )

    refused = await client.patch(path(created), json={"dose_unit": "gram"}, headers=alice)

    assert (refused.status_code, refused.json()["code"]) == (409, "dose_unit_in_use")
    await client.delete(f"{API}/meals/{meal.json()['id']}", headers=alice)
    accepted = await client.patch(path(created), json={"dose_unit": "gram"}, headers=alice)
    assert accepted.status_code == 200


@pytest.fixture
async def attempts(
    client: httpx.AsyncClient, alice: Headers
) -> AsyncIterator[dict[str, dict[str, Any]]]:
    """Every request that changes a supplement of Alice, which is unchanged at the end."""
    created = await add_supplement(client, alice)
    await client.put(f"{path(created)}/image", content=a_photo(), headers=alice)
    before = (await client.get(path(created))).json()
    yield {
        "edit": {"method": "PATCH", "url": path(created), "json": {"name": "Hacked"}},
        "replace the image": {
            "method": "PUT",
            "url": f"{path(created)}/image",
            "content": a_photo(),
        },
        "remove the image": {"method": "DELETE", "url": f"{path(created)}/image"},
        "delete": {"method": "DELETE", "url": path(created)},
    }
    assert (await client.get(path(created))).json() == before


async def test_a_visitor_changes_nothing(
    client: httpx.AsyncClient, attempts: dict[str, dict[str, Any]]
) -> None:
    attempts["add"] = {"method": "POST", "url": f"{API}/supplements", "json": MAGNESIUM}
    # Too large for an image: the answer comes before the file is read.
    attempts["replace the image"]["content"] = b"x" * (MAX_FILE_BYTES + 1)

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

    created = await add_supplement(client, alice)
    assert (await client.delete(path(created), headers=admin)).status_code == 204
    assert (await client.get(path(created))).status_code == 404


async def test_deleting_a_supplement_deletes_everything_about_it(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    deleted, kept = await add_supplement(client, alice), await add_supplement(client, alice)
    images = {}
    for each in (deleted, kept):
        response = await client.put(f"{path(each)}/image", content=a_photo(), headers=alice)
        images[each["id"]] = response.json()["url"]
    async with container.database.engine.begin() as connection:
        for table, columns, values in (
            ("restocks", "purchased_on, quantity", "now(), 60"),
            ("notifications", "user_id, title, description", "owner_id, 'title', 'text'"),
        ):
            await connection.execute(
                text(
                    f"INSERT INTO {table} (id, supplement_id, created_at, {columns})"  # noqa: S608
                    f" SELECT gen_random_uuid(), id, now(), {values} FROM supplements"
                )
            )

    assert (await client.delete(path(deleted), headers=alice)).status_code == 204

    assert (await client.get(path(deleted))).status_code == 404
    assert (await client.delete(path(deleted), headers=alice)).status_code == 404
    assert is_gone(await anonymous.get(images[deleted["id"]]))
    assert (await anonymous.get(images[kept["id"]])).status_code == 200
    async with container.database.engine.connect() as connection:
        for table in ("doses", "restocks", "notifications"):
            left = await connection.scalars(
                text(f"SELECT supplement_id FROM {table}")  # noqa: S608
            )
            assert [str(supplement_id) for supplement_id in left] == [kept["id"]], table


async def test_a_supplement_that_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    missing = f"{API}/supplements/{uuid4()}"

    for response in (
        await client.get(missing),
        await client.patch(missing, json={"name": "Zinc"}, headers=alice),
        await client.delete(missing, headers=alice),
        await client.put(f"{missing}/image", content=a_photo(), headers=alice),
        await client.delete(f"{missing}/image", headers=alice),
    ):
        assert response.status_code == 404
        assert response.json() == {"code": "not_found", "message": "Supplement not found"}
    assert (await client.get(f"{API}/supplements/1")).status_code == 422


async def test_nobody_sees_half_of_a_change(
    client: httpx.AsyncClient, container: Container
) -> None:
    alice = await container.auth.authenticate((await register(client))["access_token"])
    supplements = container.supplements
    grams = (DoseUnit.GRAM, Decimal(5))
    capsules = (DoseUnit.CAPSULE, Decimal(2))
    seen: set[tuple[DoseUnit, Decimal]] = set()

    async def edit_then_delete() -> None:
        for _ in range(20):
            for unit, amount in (grams, capsules):
                await supplements.update(alice, created.id, dose_unit=unit, dose_amount=amount)
        await supplements.delete(alice, created.id)

    async def read() -> None:
        while True:
            try:
                supplement = await supplements.get(created.id)
            except NotFoundError:
                return
            seen.add((supplement.dose_unit, supplement.dose.amount))
            seen.update((s.dose_unit, s.dose.amount) for s in await supplements.of_user(alice.id))

    created = await supplements.create(
        alice,
        name="Creatine",
        dose_unit=grams[0],
        dose_amount=grams[1],
        intakes_per_day=1,
    )
    await asyncio.gather(edit_then_delete(), read(), read(), read())

    assert seen == {grams, capsules}


async def test_deleting_an_account_deletes_its_program(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    deleted, kept = await add_supplement(client, alice), await add_supplement(client, bob)
    images = [
        (await client.put(f"{path(supplement)}/image", content=a_photo(), headers=owner)).json()
        for supplement, owner in ((deleted, alice), (kept, bob))
    ]

    assert (await client.delete(f"{API}/users/me", headers=alice)).status_code == 204

    assert (await client.get(path(deleted))).status_code == 404
    program = await client.get(f"{API}/users/{deleted['owner_id']}/supplements")
    assert program.status_code == 404
    assert is_gone(await anonymous.get(images[0]["url"]))
    # Nothing changes for the others.
    assert (await client.get(path(kept))).json()["image_url"] == images[1]["url"]
    assert (await anonymous.get(images[1]["url"])).status_code == 200
