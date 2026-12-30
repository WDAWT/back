"""The routes of the health entries, on the real database."""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import event, text

from src.adapters.sqlalchemy.health_entry_repository import SqlAlchemyHealthEntryRepository
from src.adapters.sqlalchemy.user_repository import SqlAlchemyUserRepository
from src.container import Container
from tests.integration.helpers import Headers, add, ago, bearer, register

ME = "/api/v1/users/me"
MINE, PERIODS, ENTRIES = f"{ME}/health-entries", f"{ME}/health-periods", "/api/v1/health-entries"
NO_ANSWER = {
    "weight_kg": None,
    "sleep_minutes": None,
    "sleep_quality": None,
    "digestion_quality": None,
    "stress_level": None,
    "pain_level": None,
    "fatigue_level": None,
    "has_soreness": None,
    "soreness_areas": None,
    "notes": None,
}
COMPLETE = {
    "weight_kg": 72.4,
    "sleep_minutes": 440,
    "sleep_quality": 7,
    "digestion_quality": 8,
    "stress_level": 3,
    "pain_level": 0,
    "fatigue_level": 10,
    "has_soreness": True,
    "soreness_areas": "Jambes, bas du dos",
    "notes": "Réveil à 6 h, impossible de me rendormir.",
}


async def fill_in(
    client: httpx.AsyncClient, user: Headers, starts_on: str, **answers: object
) -> dict[str, Any]:
    body = {"period": "day", "starts_on": starts_on} | (answers or {"sleep_quality": 7})
    entry: dict[str, Any] = await add(client, user, "health-entries", **body)
    return entry


async def set_up(client: httpx.AsyncClient, user: Headers, **settings: object) -> None:
    response = await client.patch(ME, json=settings, headers=user)
    assert response.status_code == 200, response.text


async def id_of(client: httpx.AsyncClient, user: Headers) -> str:
    return str((await client.get(ME, headers=user)).json()["id"])


async def history(client: httpx.AsyncClient, user: Headers, **params: int) -> dict[str, Any]:
    response = await client.get(MINE, params=params, headers=user)
    assert response.status_code == 200, response.text
    page: dict[str, Any] = response.json()
    return page


def monday(weeks_ago: int = 0) -> str:
    today = date.fromisoformat(ago(0))
    return str(today - timedelta(days=today.weekday(), weeks=weeks_ago))


def outcome(response: httpx.Response) -> object:
    return response.json()["code"] if response.is_error else response.status_code


async def test_the_life_of_an_entry(client: httpx.AsyncClient, alice: Headers) -> None:
    periods = await client.get(PERIODS, headers=alice)
    assert (periods.status_code, periods.json()) == (
        200,
        {"period": "day", "items": [{"starts_on": ago(n), "entry": None} for n in range(7)]},
    )

    entry = await fill_in(client, alice, ago(0), **COMPLETE)
    # The exact list. Before adding a field, make sure that every member may read it.
    assert entry == COMPLETE | {
        "id": entry["id"],
        "owner_id": await id_of(client, alice),
        "period": "day",
        "starts_on": ago(0),
    }
    path = f"{ENTRIES}/{entry['id']}"
    assert (await client.get(path, headers=alice)).json() == entry
    assert (await client.get(PERIODS, headers=alice)).json()["items"][0] == {
        "starts_on": ago(0),
        "entry": entry,
    }

    edited = await client.patch(
        path, json={"has_soreness": False, "sleep_quality": None, "notes": " "}, headers=alice
    )
    assert (edited.status_code, edited.json()) == (
        200,
        entry
        | {"has_soreness": False, "soreness_areas": None, "sleep_quality": None, "notes": None},
    )
    assert await history(client, alice) == {"items": [edited.json()], "total": 1}

    assert (await client.delete(path, headers=alice)).status_code == 204
    assert outcome(await client.get(path, headers=alice)) == "not_found"
    assert await history(client, alice) == {"items": [], "total": 0}
    # The day can be filled in again.
    await fill_in(client, alice, ago(0))


async def test_no_answer_is_not_a_zero(client: httpx.AsyncClient, alice: Headers) -> None:
    entry = await fill_in(client, alice, ago(3), pain_level=0)

    assert entry == entry | NO_ANSWER | {"pain_level": 0}
    assert (await history(client, alice))["items"] == [entry]


@pytest.mark.parametrize(
    ("answers", "code"),
    [
        ({}, "empty_health_entry"),
        ({"notes": "  "}, "empty_health_entry"),
        ({"soreness_areas": ""}, "empty_health_entry"),
        ({"weight_kg": 0}, "invalid_input"),
        ({"weight_kg": -1}, "invalid_input"),
        ({"weight_kg": 500.001}, "invalid_input"),
        ({"weight_kg": 72.0001}, "invalid_input"),
        ({"weight_kg": 1e300}, "invalid_input"),
        ({"weight_kg": "NaN"}, "validation_error"),
        ({"weight_kg": "72,4"}, "validation_error"),
        ({"sleep_minutes": 1441}, "invalid_input"),
        ({"sleep_minutes": -1}, "invalid_input"),
        ({"sleep_quality": 11}, "invalid_input"),
        ({"pain_level": -1}, "invalid_input"),
        ({"fatigue_level": 10**20}, "invalid_input"),
        ({"stress_level": 5.5}, "validation_error"),
        ({"digestion_quality": "good"}, "validation_error"),
        ({"has_soreness": "maybe"}, "validation_error"),
        ({"soreness_areas": "Legs"}, "invalid_input"),
        ({"has_soreness": False, "soreness_areas": "Legs"}, "invalid_input"),
        ({"has_soreness": True, "soreness_areas": "x" * 501}, "invalid_input"),
        ({"notes": "x" * 2001}, "invalid_input"),
        ({"notes": "a\0b"}, "validation_error"),
    ],
)
async def test_invalid_answers_are_refused(
    client: httpx.AsyncClient, alice: Headers, answers: dict[str, object], code: str
) -> None:
    body = {"period": "day", "starts_on": ago(0)}
    created = await client.post(ENTRIES, json=body | answers, headers=alice)
    assert (created.status_code, created.json()["code"]) == (422, code)
    assert (await history(client, alice))["total"] == 0

    # The same answers alone in an entry that exists already.
    entry = await fill_in(client, alice, ago(0), sleep_quality=7)
    edited = await client.patch(
        f"{ENTRIES}/{entry['id']}", json={"sleep_quality": None} | answers, headers=alice
    )
    assert (edited.status_code, edited.json()["code"]) == (422, code)
    assert (await history(client, alice))["items"] == [entry]


@pytest.mark.parametrize("weight", [0.001, 72.4, "72.125", 499.999, 500, f"72.{'0' * 5000}"])
async def test_a_weight_alone_keeps_its_exact_value(
    client: httpx.AsyncClient, alice: Headers, weight: float | str
) -> None:
    entry = await fill_in(client, alice, ago(0), weight_kg=weight)

    assert entry == entry | NO_ANSWER | {"weight_kg": float(weight)}
    assert (await history(client, alice))["items"] == [entry]

    path = f"{ENTRIES}/{entry['id']}"
    corrected = await client.patch(path, json={"weight_kg": 70, "pain_level": 0}, headers=alice)
    assert corrected.json() == entry | {"weight_kg": 70, "pain_level": 0}
    cleared = await client.patch(path, json={"weight_kg": None}, headers=alice)
    assert cleared.json() == entry | {"weight_kg": None, "pain_level": 0}


async def test_the_longest_texts(client: httpx.AsyncClient, alice: Headers) -> None:
    longest = {"has_soreness": True, "soreness_areas": "é" * 500, "notes": "é" * 2000}

    entry = await fill_in(client, alice, ago(0), **longest)

    assert entry == entry | longest


async def test_only_the_recent_periods_of_the_chosen_frequency(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    async def attempt(period: str, starts_on: str) -> object:
        body = {"period": period, "starts_on": starts_on, "sleep_quality": 7}
        return outcome(await client.post(ENTRIES, json=body, headers=alice))

    closed = "health_period_closed"
    assert await attempt("day", ago(6)) == 201
    assert await attempt("day", ago(7)) == closed
    assert await attempt("day", ago(-1)) == closed
    assert await attempt("week", monday()) == closed
    assert await attempt("month", monday()) == "validation_error"
    assert await attempt("day", "2027-02-30") == "validation_error"
    assert await attempt("day", "9999-12-31") == closed

    # It applies right away.
    await set_up(client, alice, health_frequency="weekly")
    assert (await client.get(PERIODS, headers=alice)).json() == {
        "period": "week",
        "items": [{"starts_on": monday(n), "entry": None} for n in range(2)],
    }
    assert await attempt("day", ago(0)) == closed
    assert await attempt("week", monday()) == 201
    assert await attempt("week", monday(1)) == 201
    assert await attempt("week", monday(2)) == closed
    assert await attempt("week", monday(-1)) == closed
    tuesday = str(date.fromisoformat(monday()) + timedelta(days=1))
    assert await attempt("week", tuesday) == closed
    assert (await history(client, alice))["total"] == 3


async def test_an_old_entry_can_still_be_corrected(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    entry = await fill_in(client, alice, ago(0))
    async with container.database.engine.begin() as connection:
        await connection.execute(text("UPDATE health_entries SET starts_on = '2020-02-29'"))
    await set_up(client, alice, health_frequency="weekly")
    path = f"{ENTRIES}/{entry['id']}"

    # Neither the day nor the owner can change.
    body = {"notes": "Tired", "starts_on": ago(0), "period": "week", "owner_id": str(uuid4())}
    edited = await client.patch(path, json=body, headers=alice)

    assert edited.json() == entry | {"notes": "Tired", "starts_on": "2020-02-29"}
    assert (await client.delete(path, headers=alice)).status_code == 204


async def test_the_order_and_the_pages(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    await set_up(client, alice, health_frequency="weekly")
    weeks = [await fill_in(client, alice, monday(n), period="week", notes="A week") for n in (1, 0)]
    await set_up(client, alice, health_frequency="daily")
    days = [await fill_in(client, alice, ago(n)) for n in (4, 6, 0, 2, 1, 5, 3)]
    # Of someone else.
    await fill_in(client, bob, ago(0))

    # The newest first. A week comes before its Monday.
    expected = sorted(
        [*weeks, *days], key=lambda entry: (entry["starts_on"], entry["period"]), reverse=True
    )
    assert await history(client, alice) == {"items": expected, "total": 9}
    pages = [await history(client, alice, limit=4, offset=offset) for offset in (0, 4, 8, 12)]
    assert [entry for page in pages for entry in page["items"]] == expected
    assert [(len(page["items"]), page["total"]) for page in pages] == [
        (4, 9),
        (4, 9),
        (1, 9),
        (0, 9),
    ]
    path = f"/api/v1/users/{await id_of(client, alice)}/health-entries"
    seen = await client.get(path, params={"limit": 4, "offset": 4}, headers=bob)
    assert seen.json() == pages[1]


@pytest.mark.parametrize("is_admin", [False, True])
async def test_the_rights_that_the_maintainer_approved(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers, is_admin: bool
) -> None:
    """An admin has no right of their own on the health of the others."""
    other = admin if is_admin else bob
    entries = [await fill_in(client, alice, ago(n), **COMPLETE) for n in range(2)]
    everything = {"items": entries, "total": 2}
    of_alice = f"/api/v1/users/{await id_of(client, alice)}/health-entries"
    path, unknown = f"{ENTRIES}/{entries[1]['id']}", f"{ENTRIES}/{uuid4()}"

    async def attempts(user: Headers, path: str) -> list[object]:
        """The deletion comes last."""
        return [
            outcome(await client.get(path, headers=user)),
            outcome(await client.patch(path, json={"notes": "Changed"}, headers=user)),
            outcome(await client.delete(path, headers=user)),
        ]

    # Shared, as it is by default.
    assert (await client.get(of_alice, headers=other)).json() == everything
    assert (await client.get(path, headers=other)).json() == entries[1]
    assert await attempts(other, path) == [200, "forbidden", "forbidden"]

    await set_up(client, alice, health_shared=False)
    hidden = await client.get(of_alice, headers=other)
    assert (hidden.status_code, hidden.json()["code"]) == (403, "health_private")
    # Exactly the answers for an entry that does not exist, so nothing tells that there is one.
    assert await attempts(other, path) == await attempts(other, unknown) == ["not_found"] * 3
    bodies = [(await client.get(each, headers=other)).json() for each in (path, unknown)]
    assert bodies[0] == bodies[1]
    # Alice still sees and changes everything.
    assert await history(client, alice) == everything
    assert (await client.get(of_alice, headers=alice)).json() == everything
    new = await fill_in(client, alice, ago(3))

    # The whole history comes back, what was written in private included.
    await set_up(client, alice, health_shared=True)
    everything = {"items": [*entries, new], "total": 3}
    assert (await client.get(of_alice, headers=other)).json() == everything

    assert await attempts(alice, path) == [200, 200, 204]


async def test_a_visitor_is_asked_to_log_in(client: httpx.AsyncClient, alice: Headers) -> None:
    entry = await fill_in(client, alice, ago(0), **COMPLETE)
    path = f"{ENTRIES}/{entry['id']}"

    for method, url in (
        ("GET", MINE),
        ("GET", PERIODS),
        ("GET", f"/api/v1/users/{entry['owner_id']}/health-entries"),
        ("POST", ENTRIES),
        *((method, path) for method in ("GET", "PATCH", "DELETE")),
    ):
        response = await client.request(method, url)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")
    # The public pages say nothing about them, not even their number.
    for url in ("/api/v1/users", f"/api/v1/users/{entry['owner_id']}"):
        assert "health" not in (await client.get(url)).text


async def test_unknown_members_and_entries(client: httpx.AsyncClient, alice: Headers) -> None:
    for method, url in (
        ("GET", f"/api/v1/users/{uuid4()}/health-entries"),
        *((method, f"{ENTRIES}/{uuid4()}") for method in ("GET", "PATCH", "DELETE")),
    ):
        response = await client.request(
            method, url, json={} if method == "PATCH" else None, headers=alice
        )
        assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert (await client.get(f"{ENTRIES}/today", headers=alice)).status_code == 422


async def test_an_entry_sent_ten_times_is_saved_once(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    body = {"period": "day", "starts_on": ago(0)}

    answers = await asyncio.gather(
        *(
            client.post(ENTRIES, json=body | {"stress_level": n}, headers=alice)
            for n in range(1, 11)
        )
    )

    assert Counter(outcome(answer) for answer in answers) == {201: 1, "health_entry_exists": 9}
    [saved] = [answer.json() for answer in answers if answer.status_code == 201]
    assert await history(client, alice) == {"items": [saved], "total": 1}


def interrupt(
    monkeypatch: pytest.MonkeyPatch,
    repository: type[Any],
    method: str,
    row_id: str,
    during: Callable[[], Awaitable[None]],
    *,
    before: bool = False,
) -> list[str]:
    """Runs `during` right after the first call of this method on this row, or right before it.

    Returns what is left to interrupt: an empty list once it is done.
    """
    left, call = [method], getattr(repository, method)

    async def patched(*args: Any, **kwargs: Any) -> Any:
        ours = left and str(args[1]) == row_id
        if ours:
            left.clear()
        if ours and before:
            await during()
        result = await call(*args, **kwargs)
        if ours and not before:
            await during()
        return result

    monkeypatch.setattr(repository, method, patched)
    return left


@pytest.mark.parametrize("first_read", ["entries", "sharing"])
@pytest.mark.parametrize("route", ["list", "entry"])
@pytest.mark.parametrize("was_shared", [True, False])
async def test_what_is_private_never_slips_into_an_answer(
    client: httpx.AsyncClient,
    alice: Headers,
    bob: Headers,
    monkeypatch: pytest.MonkeyPatch,
    first_read: str,
    route: str,
    was_shared: bool,
) -> None:
    """Right in the middle of the request of Bob, Alice stops sharing, then writes a secret.

    Or she removes the secret, then shares.
    """
    alice_id = await id_of(client, alice)
    await set_up(client, alice, health_shared=was_shared)
    entry = await fill_in(client, alice, ago(1), notes="Public" if was_shared else "Secret")
    path = f"{ENTRIES}/{entry['id']}"

    async def change() -> None:
        if was_shared:
            await set_up(client, alice, health_shared=False)
            await fill_in(client, alice, ago(0), notes="Secret")
        note = {"notes": "Secret" if was_shared else "Public"}
        assert (await client.patch(path, json=note, headers=alice)).status_code == 200
        if not was_shared:
            await set_up(client, alice, health_shared=True)

    is_list = route == "list"
    left = (
        interrupt(monkeypatch, SqlAlchemyUserRepository, "get", alice_id, change)
        if first_read == "sharing"
        else interrupt(
            monkeypatch,
            SqlAlchemyHealthEntryRepository,
            "page" if is_list else "get",
            alice_id if is_list else entry["id"],
            change,
        )
    )
    url = f"/api/v1/users/{alice_id}/health-entries" if is_list else path
    response = await client.get(url, headers=bob)

    assert "Secret" not in response.text
    # Bob gets the answer of the moment when his request started.
    if was_shared:
        assert not left
        assert response.json() == ({"items": [entry], "total": 1} if is_list else entry)
    else:
        assert outcome(response) == ("health_private" if is_list else "not_found")


async def test_a_refusal_does_the_same_work_whatever_it_hides(
    client: httpx.AsyncClient, container: Container, alice: Headers, bob: Headers
) -> None:
    """Otherwise, measuring the answers would tell how many entries a member keeps private."""
    alice_id = await id_of(client, alice)
    entries = [await fill_in(client, alice, ago(n)) for n in range(3)]
    await set_up(client, alice, health_shared=False)
    queries: list[str] = []

    def note(_connection: object, _cursor: object, query: str, *_: object) -> None:
        queries.append(query)

    async def queries_of(url: str) -> list[str]:
        queries.clear()
        assert (await client.get(url, headers=bob)).is_error
        return list(queries)

    engine = container.database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", note)
    try:
        refused_list = await queries_of(f"/api/v1/users/{alice_id}/health-entries")
        private = await queries_of(f"{ENTRIES}/{entries[0]['id']}")
        unknown = await queries_of(f"{ENTRIES}/{uuid4()}")
    finally:
        event.remove(engine, "before_cursor_execute", note)

    assert refused_list
    assert not any("health_entries" in query for query in refused_list)
    assert private == unknown
    assert any("health_entries" in query for query in private)


async def test_the_open_periods_only_show_their_own_entries(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    await fill_in(client, bob, ago(0), notes="Of Bob")
    # The day and the week that start on the same Monday.
    day = await fill_in(client, alice, monday(), notes="A day")
    await set_up(client, alice, health_frequency="weekly")
    week = await fill_in(client, alice, monday(), period="week", notes="A week")

    weeks = (await client.get(PERIODS, headers=alice)).json()["items"]
    await set_up(client, alice, health_frequency="daily")
    days = (await client.get(PERIODS, headers=alice)).json()["items"]

    assert [each["entry"] for each in weeks] == [week, None]
    assert [each["entry"] for each in days if each["entry"]] == [day]


async def test_the_frequency_changes_just_before_an_entry_is_saved(
    client: httpx.AsyncClient, alice: Headers, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def change() -> None:
        await set_up(client, alice, health_frequency="weekly")

    alice_id = await id_of(client, alice)
    left = interrupt(monkeypatch, SqlAlchemyUserRepository, "lock", alice_id, change, before=True)

    response = await client.post(
        ENTRIES, json={"period": "day", "starts_on": ago(0), "sleep_quality": 7}, headers=alice
    )

    assert not left
    assert outcome(response) == "health_period_closed"
    assert (await history(client, alice))["total"] == 0


async def test_an_entry_is_either_corrected_or_deleted(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    for _ in range(10):
        entry = await fill_in(client, alice, ago(0))
        path = f"{ENTRIES}/{entry['id']}"

        edit, deletion = await asyncio.gather(
            client.patch(path, json={"notes": "Changed"}, headers=alice),
            client.delete(path, headers=alice),
        )

        assert (outcome(edit), deletion.status_code) in {(200, 204), ("not_found", 204)}
        assert (await history(client, alice))["total"] == 0


async def test_two_changes_at_once_are_both_kept(client: httpx.AsyncClient, alice: Headers) -> None:
    entry = await fill_in(client, alice, ago(0))
    changes: list[dict[str, object]] = [{"notes": "Tired"}, {"pain_level": 2}, {"stress_level": 3}]

    answers = await asyncio.gather(
        *(
            client.patch(f"{ENTRIES}/{entry['id']}", json=change, headers=alice)
            for change in changes
        )
    )

    assert {answer.status_code for answer in answers} == {200}
    expected = entry | {"notes": "Tired", "pain_level": 2, "stress_level": 3}
    assert (await history(client, alice))["items"] == [expected]


@pytest.mark.parametrize("deleted_by_admin", [False, True])
async def test_the_entries_go_with_the_account(
    client: httpx.AsyncClient,
    container: Container,
    bob: Headers,
    admin: Headers,
    deleted_by_admin: bool,
) -> None:
    alice = bearer(await register(client, "Alice"))
    entry = await fill_in(client, alice, ago(0), **COMPLETE)
    of_bob = await fill_in(client, bob, ago(0))
    # Private or not, an admin can still delete the account.
    await set_up(client, alice, health_shared=False)

    path = f"/api/v1/users/{entry['owner_id']}" if deleted_by_admin else ME
    deletion, _ = await asyncio.gather(
        client.delete(path, headers=admin if deleted_by_admin else alice),
        client.post(
            ENTRIES,
            json={"period": "day", "starts_on": ago(1), "sleep_quality": 7},
            headers=alice,
        ),
    )

    assert deletion.status_code == 204
    async with container.database.engine.connect() as connection:
        left = await connection.scalars(text("SELECT id::text FROM health_entries"))
        assert left.all() == [of_bob["id"]]
