"""Restocks and the stock left, through the API and on the real database."""

import asyncio
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import text

from src.adapters.system_clock import SystemClock
from src.container import Container
from src.domain.model.supplement import DoseUnit
from tests.integration.helpers import Headers, add_supplement

API = "/api/v1"
MY_PROGRAM = f"{API}/users/me/supplements"


def ago(days: int) -> str:
    """A date as the API writes it. A negative number gives a date to come."""
    return str(SystemClock().today() - timedelta(days=days))


def restocks_of(supplement: dict[str, Any]) -> str:
    return f"{API}/supplements/{supplement['id']}/restocks"


async def buy(
    client: httpx.AsyncClient,
    owner: Headers,
    supplement: dict[str, Any],
    purchased_on: str,
    quantity: float = 120,
) -> dict[str, Any]:
    body = {"purchased_on": purchased_on, "quantity": quantity}
    response = await client.post(restocks_of(supplement), json=body, headers=owner)
    assert response.status_code == 201, response.text
    restock: dict[str, Any] = response.json()
    assert restock == body | {"id": restock["id"]}
    return restock


async def test_the_owner_follows_the_stock(client: httpx.AsyncClient, alice: Headers) -> None:
    supplement = await add_supplement(client, alice)

    async def program() -> tuple[float | None, str | None]:
        [mine] = (await client.get(MY_PROGRAM, headers=alice)).json()
        # Everything the public can see, and these two fields only.
        stock = mine.pop("estimated_stock"), mine.pop("runs_out_on")
        assert mine == supplement
        return stock

    assert await program() == (None, None)

    first = await buy(client, alice, supplement, ago(10))
    assert await program() == (80, ago(-20))

    second = await buy(client, alice, supplement, ago(0), 30.5)
    assert await program() == (110.5, ago(-27))

    history = await client.get(restocks_of(supplement), headers=alice)
    assert (history.status_code, history.json()) == (200, [second, first])

    for restock in (second, first):
        response = await client.delete(f"{API}/restocks/{restock['id']}", headers=alice)
        assert response.status_code == 204
        assert (await client.delete(response.request.url.path, headers=alice)).status_code == 404

    assert await program() == (None, None)
    assert (await client.get(restocks_of(supplement), headers=alice)).json() == []


async def test_a_new_dose_only_counts_from_today(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    whey = {"dose_unit": "gram", "dose_amount": 20, "intakes_per_day": 1}
    supplement = await add_supplement(client, alice, **whey)
    async with container.database.engine.begin() as connection:
        await connection.execute(text("UPDATE doses SET starts_on = starts_on - 7"))
    await buy(client, alice, supplement, ago(7), 500)

    await client.patch(
        f"{API}/supplements/{supplement['id']}", json={"dose_amount": 5}, headers=alice
    )

    [mine] = (await client.get(MY_PROGRAM, headers=alice)).json()
    assert (mine["estimated_stock"], mine["runs_out_on"]) == (360, ago(-72))


async def test_each_supplement_has_its_own_restocks(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    names = ["Zinc", "Creatine", "Whey"]
    supplements = [await add_supplement(client, alice, name=name) for name in names]
    other = await add_supplement(client, bob)
    creatine = await buy(client, alice, supplements[1], ago(0), 40)
    await buy(client, alice, supplements[2], ago(0), 20)
    await buy(client, bob, other, ago(0), 80)

    mine = (await client.get(MY_PROGRAM, headers=alice)).json()
    history = (await client.get(restocks_of(supplements[1]), headers=alice)).json()

    assert [(each["name"], each["estimated_stock"]) for each in mine] == [
        ("Zinc", None),
        ("Creatine", 40),
        ("Whey", 20),
    ]
    assert history == [creatine]


async def test_nobody_else_sees_or_changes_the_restocks(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    supplement = await add_supplement(client, alice)
    restock = await buy(client, alice, supplement, ago(0))
    body = {"purchased_on": ago(0), "quantity": 1}
    attempts: list[dict[str, Any]] = [
        {"method": "GET", "url": restocks_of(supplement)},
        {"method": "POST", "url": restocks_of(supplement), "json": body},
        {"method": "DELETE", "url": f"{API}/restocks/{restock['id']}"},
    ]

    for stranger in (bob, admin):
        for attempt in attempts:
            response = await client.request(**attempt, headers=stranger)
            assert (response.status_code, response.json()["code"]) == (403, "forbidden"), attempt
        assert (await client.get(MY_PROGRAM, headers=stranger)).json() == []
        for public in (
            client.get(f"{API}/supplements/{supplement['id']}", headers=stranger),
            client.get(f"{API}/users/{supplement['owner_id']}/supplements", headers=stranger),
        ):
            # The stock would add fields.
            assert (await public).json() in (supplement, [supplement])
    for attempt in [*attempts, {"method": "GET", "url": MY_PROGRAM}]:
        response = await client.request(**attempt)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")

    assert (await client.get(restocks_of(supplement), headers=alice)).json() == [restock]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"purchased_on": ago(-2)}, "future_purchase"),
        ({"purchased_on": "2027-02-30"}, "validation_error"),
        ({"purchased_on": "yesterday"}, "validation_error"),
        ({"purchased_on": None}, "validation_error"),
        ({"quantity": 0}, "invalid_quantity"),
        ({"quantity": -5}, "invalid_quantity"),
        ({"quantity": 0.0001}, "invalid_quantity"),
        ({"quantity": 1e300}, "invalid_quantity"),
        ({"quantity": "NaN"}, "validation_error"),
        ({"quantity": None}, "validation_error"),
    ],
    ids=[
        "in two days",
        "no such day",
        "not a date",
        "no date",
        "zero",
        "negative",
        "four decimals",
        "huge",
        "not a number",
        "no quantity",
    ],
)
async def test_refused_restocks(
    client: httpx.AsyncClient, alice: Headers, changes: dict[str, object], code: str
) -> None:
    supplement = await add_supplement(client, alice)
    body = {"purchased_on": ago(0), "quantity": 1} | changes

    response = await client.post(restocks_of(supplement), json=body, headers=alice)

    assert (response.status_code, response.json()["code"]) == (422, code)
    assert (await client.get(restocks_of(supplement), headers=alice)).json() == []


async def test_dates_and_quantities_at_the_limits(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    forever = await add_supplement(client, alice, dose_amount=0.001, days_per_week=1)
    long_ago = await add_supplement(client, alice)
    await buy(client, alice, forever, ago(0), 9999999.999)
    await buy(client, alice, long_ago, "0001-01-01", 0.001)

    program = (await client.get(MY_PROGRAM, headers=alice)).json()

    assert [(each["estimated_stock"], each["runs_out_on"]) for each in program] == [
        (9999999.999, "9999-12-31"),
        (0, "0001-01-01"),
    ]


async def test_the_unit_cannot_change_while_there_are_restocks(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    supplement = await add_supplement(client, alice)
    restock = await buy(client, alice, supplement, ago(0))
    url = f"{API}/supplements/{supplement['id']}"

    refused = await client.patch(url, json={"dose_unit": "gram", "name": "Zinc"}, headers=alice)

    assert (refused.status_code, refused.json()["code"]) == (409, "dose_unit_in_use")
    assert (await client.get(url)).json() == supplement

    await client.delete(f"{API}/restocks/{restock['id']}", headers=alice)
    accepted = await client.patch(url, json={"dose_unit": "gram"}, headers=alice)
    assert (accepted.status_code, accepted.json()["dose_unit"]) == (200, "gram")


async def test_a_restock_waits_for_the_change_of_unit_in_progress(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    supplement = await add_supplement(client, alice)
    body = {"purchased_on": ago(0), "quantity": 500}

    async with container.database.unit_of_work() as work:
        before = await work.supplements.lock(UUID(supplement["id"]))
        purchase = asyncio.create_task(
            client.post(restocks_of(supplement), json=body, headers=alice)
        )
        await asyncio.sleep(0.3)
        # Otherwise 500 capsules would become 500 grams.
        assert not purchase.done()
        after = before.edited({"dose_unit": DoseUnit.GRAM}, SystemClock().today())
        await work.supplements.update(after)
        await work.commit()

    assert (await purchase).status_code == 201


async def test_what_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    supplement = await add_supplement(client, alice)
    restock = await buy(client, alice, supplement, ago(0))
    await client.delete(f"{API}/supplements/{supplement['id']}", headers=alice)
    body = {"purchased_on": ago(0), "quantity": 1}

    for url in (restocks_of(supplement), restocks_of({"id": uuid4()})):
        for response in (
            await client.get(url, headers=alice),
            await client.post(url, json=body, headers=alice),
        ):
            assert response.status_code == 404
            assert response.json() == {"code": "not_found", "message": "Supplement not found"}
    for restock_id in (restock["id"], uuid4()):
        response = await client.delete(f"{API}/restocks/{restock_id}", headers=alice)
        assert response.status_code == 404
        assert response.json() == {"code": "not_found", "message": "Restock not found"}
    assert (await client.delete(f"{API}/restocks/1", headers=alice)).status_code == 422
