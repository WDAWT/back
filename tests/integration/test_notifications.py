"""Reminders and notifications, through the API and on the real database."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest

from src.adapters.sqlalchemy.notification_repository import SqlAlchemyNotificationRepository
from src.adapters.system_clock import SystemClock
from src.container import Container
from src.domain.model.notification import Notification
from tests.integration.helpers import Headers, add_supplement, ago, buy

API = "/api/v1"
NOTIFICATIONS = f"{API}/notifications"
JOB = f"{API}/admin/jobs/restock-reminders"


async def turn_reminders(client: httpx.AsyncClient, user: Headers, *, on: bool) -> None:
    response = await client.patch(
        f"{API}/users/me", json={"restock_reminders_enabled": on}, headers=user
    )
    assert response.status_code == 200


@pytest.fixture
async def alice(client: httpx.AsyncClient, alice: Headers) -> Headers:
    """Wants to be warned."""
    await turn_reminders(client, alice, on=True)
    return alice


async def add_ending(
    client: httpx.AsyncClient, owner: Headers, days: int, **fields: object
) -> dict[str, Any]:
    """Adds a supplement, bought in a quantity that lasts for this number of days from now."""
    supplement = await add_supplement(client, owner, **fields)
    await buy(client, owner, supplement, ago(100), 4 * (100 + days))
    return supplement


async def run_job(client: httpx.AsyncClient, admin: Headers) -> int:
    response = await client.post(JOB, headers=admin)
    assert response.status_code == 200, response.text
    [(field, created)] = response.json().items()
    assert field == "created"
    return int(created)


async def read(client: httpx.AsyncClient, user: Headers, **params: Any) -> dict[str, Any]:
    response = await client.get(NOTIFICATIONS, params=params, headers=user)
    assert response.status_code == 200, response.text
    page: dict[str, Any] = response.json()
    return page


async def test_from_the_reminder_to_its_deletion(
    client: httpx.AsyncClient, alice: Headers, admin: Headers
) -> None:
    shop = {"purchase_url": "https://example.com/magnesium", "affiliate_code": "ALICE10"}
    supplement = await add_ending(client, alice, 7, name="Magnésium", **shop)
    assert await read(client, alice) == {"items": [], "total": 0, "unread": 0}

    assert await run_job(client, admin) == 1

    page = await read(client, alice)
    [reminder] = page["items"]
    # The text itself is checked by the unit tests.
    assert "Magnésium" in reminder.pop("title")
    assert str((SystemClock().today() + timedelta(days=7)).year) in reminder.pop("description")
    created_at = datetime.fromisoformat(reminder.pop("created_at"))
    assert abs(SystemClock().now() - created_at) < timedelta(minutes=1)
    url = f"{NOTIFICATIONS}/{reminder.pop('id')}"
    assert reminder == {"supplement_id": supplement["id"], "read_at": None} | shop
    assert (page["total"], page["unread"]) == (1, 1)

    assert (await client.patch(f"{url}/read", headers=alice)).status_code == 204
    page = await read(client, alice)
    assert datetime.fromisoformat(page["items"][0]["read_at"]) > created_at
    assert (page["total"], page["unread"]) == (1, 0)
    assert await read(client, alice, unread_only=True) == {"items": [], "total": 0, "unread": 0}

    assert (await client.delete(url, headers=alice)).status_code == 204
    assert (await client.delete(url, headers=alice)).status_code == 404
    assert await run_job(client, admin) == 0
    assert await read(client, alice) == {"items": [], "total": 0, "unread": 0}


async def test_who_is_warned(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    for days in (-3, 0, 5, 7, 8, 30):
        await add_ending(client, alice, days, name=f"{days} days left")
    await add_supplement(client, alice, name="Never bought")
    await add_ending(client, bob, 5)

    assert await run_job(client, admin) == 4

    page = await read(client, alice)
    warned = {each["title"].split("\N{NO-BREAK SPACE}")[0] for each in page["items"]}
    assert warned == {"-3 days left", "0 days left", "5 days left", "7 days left"}
    assert {each["purchase_url"] for each in page["items"]} == {None}

    # Bob has not turned the reminders on. Nothing was lost in the meantime.
    assert (await read(client, bob))["total"] == 0
    await turn_reminders(client, bob, on=True)
    assert await run_job(client, admin) == 1
    assert (await read(client, bob))["total"] == 1


async def test_the_job_leaves_out_those_who_do_not_want_reminders(
    client: httpx.AsyncClient, container: Container, alice: Headers, bob: Headers
) -> None:
    supplement = await add_supplement(client, alice)
    await add_supplement(client, bob)

    async with container.database.unit_of_work() as work:
        [found] = await work.supplements.with_reminders()

    assert str(found.id) == supplement["id"]


async def test_two_servers_running_the_job_together_create_one_reminder(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    for name in ("Zinc", "Creatine", "Whey"):
        await add_ending(client, alice, 7, name=name)

    created = await asyncio.gather(*(container.reminders.run() for _ in range(4)))

    assert sum(created) == 3
    assert (await read(client, alice))["total"] == 3


async def test_only_one_server_marks_a_restock(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    """Even without the locks taken before it."""
    supplement = await add_supplement(client, alice)
    await buy(client, alice, supplement, ago(0))
    supplement_id, now = UUID(supplement["id"]), SystemClock().now()

    async with container.database.unit_of_work() as first:
        [restock] = await first.restocks.of_supplement(supplement_id)
        assert await first.restocks.mark_reminded(restock.id, now)

        async def second_server() -> bool:
            async with container.database.unit_of_work() as second:
                return await second.restocks.mark_reminded(restock.id, now)

        second = asyncio.create_task(second_server())
        await asyncio.sleep(0.3)
        assert not second.done()
        await first.commit()

    assert not await second
    async with container.database.unit_of_work() as work:
        [saved] = await work.restocks.of_supplement(supplement_id)
        assert saved == replace(restock, reminded_at=now)
        assert not await work.restocks.mark_reminded(uuid4(), now)


@pytest.mark.parametrize("deleted", ["account", "supplement"])
async def test_something_deleted_while_its_reminder_is_created(
    client: httpx.AsyncClient,
    container: Container,
    alice: Headers,
    admin: Headers,
    monkeypatch: pytest.MonkeyPatch,
    deleted: str,
) -> None:
    supplement = await add_ending(client, alice, 7)
    url = "users/me" if deleted == "account" else f"supplements/{supplement['id']}"
    deletions = []
    add = SqlAlchemyNotificationRepository.add

    async def add_after_the_deletion_starts(
        repository: SqlAlchemyNotificationRepository, notification: Notification
    ) -> None:
        deletions.append(asyncio.create_task(client.delete(f"{API}/{url}", headers=alice)))
        await asyncio.sleep(0.3)
        await add(repository, notification)

    monkeypatch.setattr(SqlAlchemyNotificationRepository, "add", add_after_the_deletion_starts)

    # Neither waits for the other forever: PostgreSQL would cancel one of them.
    assert await run_job(client, admin) == 1
    [deletion] = deletions
    assert (await deletion).status_code == 204
    if deleted == "supplement":
        assert (await read(client, alice))["total"] == 0


async def test_what_changes_just_before_the_job_reads_it(
    client: httpx.AsyncClient,
    container: Container,
    alice: Headers,
    bob: Headers,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await turn_reminders(client, bob, on=True)
    await add_ending(client, alice, 7)
    await add_ending(client, bob, 7)

    async with container.database.unit_of_work() as work:
        supplements = await work.supplements.with_reminders()
        first, second = [await work.users.lock(each.owner_id) for each in supplements]
        job = asyncio.create_task(container.reminders.run())
        await asyncio.sleep(0.3)
        assert not job.done()
        await work.users.delete(first.id)
        await work.users.update(replace(second, restock_reminders_enabled=False))
        await work.commit()

    assert await job == 0
    assert (await read(client, bob))["total"] == 0
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


async def test_pages(client: httpx.AsyncClient, alice: Headers, admin: Headers) -> None:
    for number in range(5):
        await add_ending(client, alice, 7, name=f"{number}")
        assert await run_job(client, admin) == 1
    everything = (await read(client, alice))["items"]
    assert [each["title"][0] for each in everything] == ["4", "3", "2", "1", "0"]

    await client.patch(f"{NOTIFICATIONS}/{everything[1]['id']}/read", headers=alice)
    everything = (await read(client, alice))["items"]
    unread = [each for each in everything if each["read_at"] is None]

    for offset in range(0, 6, 2):
        page = await read(client, alice, limit=2, offset=offset)
        assert page == {"items": everything[offset : offset + 2], "total": 5, "unread": 4}
        page = await read(client, alice, unread_only=True, limit=2, offset=offset)
        assert page == {"items": unread[offset : offset + 2], "total": 4, "unread": 4}
    for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}, {"unread_only": "maybe"}):
        response = await client.get(NOTIFICATIONS, params=params, headers=alice)
        assert (response.status_code, response.json()["code"]) == (422, "validation_error")


async def test_notifications_created_together_keep_their_order(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    user_id = (await client.get(f"{API}/users/me", headers=alice)).json()["id"]
    now = SystemClock().now()
    async with container.database.unit_of_work() as work:
        for _ in range(20):
            await work.notifications.add(Notification(uuid4(), user_id, "Title", "Text", now))
        await work.commit()

    pages = [await read(client, alice, limit=1, offset=offset) for offset in range(20)]

    assert len({page["items"][0]["id"] for page in pages}) == 20
    assert pages[0]["items"][0]["supplement_id"] is None


async def test_nobody_else_sees_or_changes_a_notification(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    await add_ending(client, alice, 7)
    await run_job(client, admin)
    before = await read(client, alice)
    url = f"{NOTIFICATIONS}/{before['items'][0]['id']}"

    for stranger in (bob, admin):
        assert await read(client, stranger) == {"items": [], "total": 0, "unread": 0}
        for attempt in (
            client.patch(f"{url}/read", headers=stranger),
            client.delete(url, headers=stranger),
        ):
            response = await attempt
            assert (response.status_code, response.json()["code"]) == (403, "forbidden")
    for attempt in (client.get(NOTIFICATIONS), client.patch(f"{url}/read"), client.delete(url)):
        response = await attempt
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")

    assert await read(client, alice) == before


async def test_only_an_admin_runs_the_job(client: httpx.AsyncClient, alice: Headers) -> None:
    await add_ending(client, alice, 7)

    for headers, status in ((alice, 403), ({}, 401)):
        assert (await client.post(JOB, headers=headers)).status_code == status

    assert (await read(client, alice))["total"] == 0


async def test_what_does_not_exist(client: httpx.AsyncClient, alice: Headers) -> None:
    for name, status in ((uuid4(), 404), ("1", 422)):
        url = f"{NOTIFICATIONS}/{name}"
        for attempt in (
            client.patch(f"{url}/read", headers=alice),
            client.delete(url, headers=alice),
        ):
            assert (await attempt).status_code == status
