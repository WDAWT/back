"""The restock e-mails and the calendar, from the settings to the mailbox."""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text

from src.adapters.smtp.mailer import SmtpMailer
from src.adapters.sqlalchemy.restock_calendar_repository import (
    SqlAlchemyRestockCalendarRepository,
)
from src.adapters.sqlalchemy.supplement_repository import SqlAlchemySupplementRepository
from src.container import Container
from src.domain.model.supplement import Dose, DoseUnit, Supplement
from tests.integration.helpers import (
    Headers,
    Mailbox,
    add_ending,
    add_supplement,
    ago,
    before_reading,
    buy,
    token_in,
)

API = "/api/v1"
MINE = f"{API}/users/me/restock-emails"
JOB = f"{API}/admin/jobs/restock-emails"
SITE = "http://localhost:3000"


async def execute(container: Container, statement: str) -> None:
    async with container.database.engine.begin() as connection:
        await connection.execute(text(statement))


@pytest.fixture(autouse=True)
async def confirmed(
    container: Container, mailbox: Mailbox, alice: Headers, bob: Headers, admin: Headers
) -> None:
    """Everybody has confirmed their address, and thrown the first e-mail away."""
    await execute(container, "UPDATE users SET email_verified_at = now()")
    await mailbox.empty()


def unreachable(container: Container) -> SmtpMailer:
    """A mailer for a port that nobody listens to."""
    settings = container.settings
    return SmtpMailer(
        host=settings.smtp_host,
        port=1,
        security=settings.smtp_security,
        username="",
        password="",
        sender=settings.email_from,
    )


async def change(client: httpx.AsyncClient, user: Headers, **settings: object) -> dict[str, Any]:
    response = await client.patch(MINE, json=settings, headers=user)
    assert response.status_code == 200, response.text
    changed: dict[str, Any] = response.json()
    assert (await client.get(MINE, headers=user)).json() == changed
    return changed


async def run_job(client: httpx.AsyncClient, admin: Headers) -> int:
    response = await client.post(JOB, headers=admin)
    assert response.status_code == 200, response.text
    [(field, sent)] = response.json().items()
    assert field == "sent"
    return int(sent)


async def age_the_doses(container: Container) -> None:
    """Editing a dose on its first day would correct it, for the days before too."""
    await execute(container, "UPDATE doses SET starts_on = starts_on - 100")


def pause_before(
    monkeypatch: pytest.MonkeyPatch, method: str, request: Callable[[], Awaitable[httpx.Response]]
) -> list[asyncio.Task[httpx.Response]]:
    """Starts another request when the first one is about to write a calendar.

    Leaves it enough time to finish, unless it waits for the first one as it should.
    """
    started: list[asyncio.Task[httpx.Response]] = []
    write = getattr(SqlAlchemyRestockCalendarRepository, method)

    async def write_later(repository: SqlAlchemyRestockCalendarRepository, calendar: Any) -> None:
        if not started:
            started.append(asyncio.ensure_future(request()))
            await asyncio.sleep(0.3)
        await write(repository, calendar)

    monkeypatch.setattr(SqlAlchemyRestockCalendarRepository, method, write_later)
    return started


def description(calendar: httpx.Response) -> str:
    """The one of the event, as a calendar shows it."""
    assert calendar.status_code == 200, calendar.text
    found = re.search("DESCRIPTION:(.*)", calendar.text.replace("\r\n ", ""))
    return found[1].strip().replace("\\n", "\n") if found else ""


def uid(calendar: httpx.Response) -> str:
    [found] = re.findall("\r\nUID:(.*)\r\n", calendar.text)
    return str(found)


async def test_from_the_settings_to_the_calendar(
    client: httpx.AsyncClient, mailbox: Mailbox, alice: Headers, admin: Headers
) -> None:
    assert (await client.get(MINE, headers=alice)).json() == {
        "enabled": False,
        "threshold_days": 30,
        "language": "fr",
        "next_email_count": 0,
        "calendar": None,
    }
    shop = {"purchase_url": "https://example.com/magnesium", "affiliate_code": "ALICE10"}
    magnesium = await add_ending(client, alice, 12, name="Magnésium", **shop)
    await add_ending(client, alice, 61, name="Zinc")
    await add_supplement(client, alice, name="Never bought")

    settings = await change(client, alice, enabled=True, threshold_days=60)
    assert (settings["enabled"], settings["next_email_count"]) == (True, 1)
    token = settings["calendar"].pop("token")
    empty = {"status": "not_added", "read_at": None, "file_day": None, "event": None}
    assert settings["calendar"] == empty

    assert await run_job(client, admin) == 1
    assert await run_job(client, admin) == 0

    [received] = await mailbox.read()
    assert received["To"][0]["Address"] == "alice@example.com"
    assert received["Subject"] == "Magnésium\N{NO-BREAK SPACE}: à réapprovisionner"
    assert "Reste 12 jours." in received["Text"]
    assert token_in(received["Text"]) == token
    for version in (received["Text"], received["HTML"]):
        for link in (f"{SITE}/calendar#token=", f"{SITE}/me", f"{SITE}/settings#reminders"):
            assert link in version
        assert shop["purchase_url"] in version
        assert "Zinc" not in version

    # What the page of the calendar needs, without logging in.
    event = {"day": ago(-5), "supplements": ["Magnésium"]}
    page = await client.get(f"{API}/calendars/{token}")
    assert (page.status_code, page.json()) == (200, empty | {"event": event, "language": "fr"})

    subscribed = await client.get(f"/calendars/{token}.ics")
    assert subscribed.headers["Content-Type"] == "text/calendar; charset=utf-8"
    assert subscribed.headers["Cache-Control"] == "private, no-cache"
    assert subscribed.headers["Content-Disposition"] == 'inline; filename="wdawt.ics"'
    assert "\r\nX-WR-CALNAME:WDAWT" in subscribed.text
    assert description(subscribed).replace("\N{NO-BREAK SPACE}", " ") == (
        "À racheter :\n\nMagnésium\nhttps://example.com/magnesium\nCode promo : ALICE10\n\n"
        f"La liste à jour :\n{SITE}/me"
    )
    assert (await client.get(MINE, headers=alice)).json()["calendar"]["status"] == "connected"

    # Enough for a long time.
    await buy(client, alice, magnesium, ago(0), 400)
    assert "BEGIN:VEVENT" not in (await client.get(f"/calendars/{token}.ics")).text
    assert (await client.get(f"{API}/calendars/{token}")).json()["event"] is None


async def test_everything_in_english(
    client: httpx.AsyncClient, mailbox: Mailbox, alice: Headers, admin: Headers
) -> None:
    for name, days in (("Whey", 20), ("Zinc", 3)):
        await add_ending(client, alice, days, name=name)
    settings = await change(client, alice, enabled=True, language="en")

    assert await run_job(client, admin) == 1

    assert (await mailbox.last())["Subject"] == "2 supplements to buy again"
    calendar = await client.get(f"/calendars/{settings['calendar']['token']}.ics")
    assert description(calendar).startswith("To buy:\n\nZinc\n\nWhey\n\n")


async def test_the_e_mails_need_a_confirmed_address(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    await execute(container, "UPDATE users SET email_verified_at = NULL")

    refused = await client.patch(MINE, json={"enabled": True}, headers=alice)

    assert (refused.status_code, refused.json()["code"]) == (409, "email_not_verified")
    assert (await client.get(MINE, headers=alice)).json()["enabled"] is False
    assert (await change(client, alice, threshold_days=80))["threshold_days"] == 80


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"threshold_days": 7}, "invalid_threshold"),
        ({"threshold_days": 366, "enabled": True}, "invalid_threshold"),
        ({"threshold_days": 30.5}, "validation_error"),
        ({"threshold_days": None}, "validation_error"),
        ({"threshold_days": 10**12}, "invalid_threshold"),
        ({"enabled": None}, "validation_error"),
        ({"language": "de"}, "validation_error"),
    ],
)
async def test_wrong_settings_change_nothing(
    client: httpx.AsyncClient, alice: Headers, body: dict[str, object], code: str
) -> None:
    before = (await client.get(MINE, headers=alice)).json()

    refused = await client.patch(MINE, json=body, headers=alice)

    assert (refused.status_code, refused.json()["code"]) == (422, code)
    assert (await client.get(MINE, headers=alice)).json() == before


async def test_everyone_has_their_own_settings(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    mine = await change(client, alice, enabled=True, threshold_days=8)
    his = await change(client, bob, enabled=True)

    assert (mine["threshold_days"], his["threshold_days"]) == (8, 30)
    assert mine["calendar"]["token"] != his["calendar"]["token"]


async def test_who_can_use_the_routes(client: httpx.AsyncClient, alice: Headers) -> None:
    for attempt in (
        client.get(MINE),
        client.patch(MINE, json={}),
        client.post(f"{MINE}/calendar-token"),
        client.post(JOB),
    ):
        response = await attempt
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")
    refused = await client.post(JOB, headers=alice)
    assert (refused.status_code, refused.json()["code"]) == (403, "forbidden")


async def test_a_new_address(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    missing = await client.post(f"{MINE}/calendar-token", headers=bob)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    await add_ending(client, alice, 12)
    former = (await change(client, alice, enabled=True))["calendar"]["token"]
    await run_job(client, admin)
    file = await client.get(f"/calendars/{former}/event.ics")
    await client.get(f"/calendars/{former}.ics")

    changed = await client.post(f"{MINE}/calendar-token", headers=alice)

    assert changed.status_code == 200
    calendar = changed.json()["calendar"]
    assert calendar["token"] != former
    # The file that they added is still in their calendar.
    assert (calendar["status"], calendar["read_at"]) == ("file_added", None)
    for path in (f"{API}/calendars/{former}", f"/calendars/{former}.ics"):
        gone = await client.get(path)
        assert (gone.status_code, gone.json()["code"]) == (404, "not_found")
    # The same event as in the file: adding it again moves it.
    renewed = await client.get(f"/calendars/{calendar['token']}/event.ics")
    assert uid(renewed) == uid(file)
    assert (await client.get(f"/calendars/{calendar['token']}.ics")).status_code == 200


async def test_the_file_with_the_event(
    client: httpx.AsyncClient, alice: Headers, admin: Headers
) -> None:
    supplement = await add_ending(client, alice, 12)
    token = (await change(client, alice, enabled=True))["calendar"]["token"]
    url = f"/calendars/{token}/event.ics"
    nothing = await client.get(url)
    assert (nothing.status_code, nothing.json()["code"]) == (404, "not_found")
    await run_job(client, admin)

    file = await client.get(url)

    day = ago(-5)
    assert file.headers["Content-Disposition"] == f'inline; filename="wdawt-{day}.ics"'
    # The name of a calendar is for those who subscribe.
    assert "X-WR-CALNAME" not in file.text
    assert f"DTSTART;VALUE=DATE:{day.replace('-', '')}\r\n" in file.text
    page = (await client.get(f"{API}/calendars/{token}")).json()
    assert (page["status"], page["file_day"], page["read_at"]) == ("file_added", day, None)

    # Not enough to leave the list: only the day changes.
    await buy(client, alice, supplement, ago(0), 4 * 10)
    page = (await client.get(f"{API}/calendars/{token}")).json()
    assert (page["status"], page["file_day"]) == ("file_outdated", day)
    assert page["event"]["day"] == ago(-15)


async def test_a_browser_is_not_a_calendar(client: httpx.AsyncClient, alice: Headers) -> None:
    token = (await change(client, alice, enabled=True))["calendar"]["token"]
    url = f"/calendars/{token}.ics"

    seen = await client.get(url, headers={"Sec-Fetch-Mode": "navigate"})
    assert seen.text.startswith("BEGIN:VCALENDAR")
    assert (await client.get(f"{API}/calendars/{token}")).json()["status"] == "not_added"

    # Some calendars only ask whether it changed before reading it.
    asked = await client.head(url)
    assert (asked.status_code, asked.content) == (200, b"")
    assert (await client.get(f"{API}/calendars/{token}")).json()["status"] == "connected"


async def test_nobody_guesses_an_address(client: httpx.AsyncClient, alice: Headers) -> None:
    await change(client, alice, enabled=True)
    user_id = (await client.get(f"{API}/users/me", headers=alice)).json()["id"]

    for token, status, code in (
        ("a-token", 404, "not_found"),
        (user_id, 404, "not_found"),
        ("é", 404, "not_found"),
        ("%00", 422, "validation_error"),
    ):
        for path in (
            f"{API}/calendars/{token}",
            f"/calendars/{token}.ics",
            f"/calendars/{token}/event.ics",
        ):
            response = await client.get(path)
            assert (response.status_code, response.json()["code"]) == (status, code)


async def test_the_e_mails_off_empty_the_calendar(
    client: httpx.AsyncClient, alice: Headers, admin: Headers
) -> None:
    await add_ending(client, alice, 12)
    token = (await change(client, alice, enabled=True))["calendar"]["token"]
    await run_job(client, admin)
    assert description(await client.get(f"/calendars/{token}.ics"))

    settings = await change(client, alice, enabled=False)
    assert (settings["calendar"]["token"], settings["calendar"]["event"]) == (token, None)
    assert description(await client.get(f"/calendars/{token}.ics")) == ""
    assert await run_job(client, admin) == 0

    assert (await change(client, alice, enabled=True))["next_email_count"] == 1


async def test_an_account_and_its_calendar_disappear_together(
    client: httpx.AsyncClient, alice: Headers
) -> None:
    token = (await change(client, alice, enabled=True))["calendar"]["token"]

    assert (await client.delete(f"{API}/users/me", headers=alice)).status_code == 204

    assert (await client.get(f"/calendars/{token}.ics")).status_code == 404


async def test_the_mark_of_an_e_mail_is_not_shown_and_not_lost(
    client: httpx.AsyncClient, alice: Headers, admin: Headers
) -> None:
    supplement = await add_ending(client, alice, 12)
    await change(client, alice, enabled=True)
    await run_job(client, admin)
    url = f"{API}/supplements/{supplement['id']}"
    assert not [name for name in (await client.get(url, headers=alice)).json() if "email" in name]

    edited = await client.patch(url, json={"name": "Whey"}, headers=alice)

    assert edited.status_code == 200
    assert await run_job(client, admin) == 0


@pytest.mark.parametrize("change_name", ["purchase", "smaller dose"])
async def test_the_mark_goes_as_soon_as_the_stock_is_above_the_threshold(
    client: httpx.AsyncClient,
    container: Container,
    alice: Headers,
    admin: Headers,
    change_name: str,
) -> None:
    supplement = await add_ending(client, alice, 16)
    await age_the_doses(container)
    await change(client, alice, enabled=True)
    await run_job(client, admin)
    url = f"{API}/supplements/{supplement['id']}"

    async def is_marked() -> bool:
        async with container.database.engine.connect() as connection:
            query = "SELECT restock_emailed_at IS NOT NULL FROM supplements"
            return bool(await connection.scalar(text(query)))

    # Up to 30 days exactly, then one more.
    if change_name == "purchase":
        await buy(client, alice, supplement, ago(0), 4 * 14)
        assert await is_marked()
        await buy(client, alice, supplement, ago(0), 4)
    else:
        # Twice a day, with the 64 capsules that are left.
        await client.patch(url, json={"dose_amount": 1.06}, headers=alice)
        assert await is_marked()
        await client.patch(url, json={"dose_amount": 1.03}, headers=alice)
    assert not await is_marked()


async def test_two_servers_running_the_job_together_send_one_e_mail(
    client: httpx.AsyncClient,
    container: Container,
    mailbox: Mailbox,
    alice: Headers,
    bob: Headers,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for user in (alice, bob):
        await add_ending(client, user, 12)
        await change(client, user, enabled=True)
    mark = SqlAlchemySupplementRepository.mark_emailed

    async def leave_time_to_the_others(
        repository: SqlAlchemySupplementRepository, *args: Any
    ) -> None:
        await asyncio.sleep(0.1)
        await mark(repository, *args)

    monkeypatch.setattr(SqlAlchemySupplementRepository, "mark_emailed", leave_time_to_the_others)

    sent = await asyncio.gather(*(container.restock_emails.run() for _ in range(4)))

    assert sum(sent) == 2
    received = await mailbox.read()
    assert {each["To"][0]["Address"] for each in received} == {
        "alice@example.com",
        "bob@example.com",
    }
    assert len(received) == 2


async def test_an_e_mail_that_does_not_leave_is_not_lost(
    client: httpx.AsyncClient,
    container: Container,
    mailbox: Mailbox,
    alice: Headers,
    admin: Headers,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await add_ending(client, alice, 12)
    settings = await change(client, alice, enabled=True)
    with monkeypatch.context() as patch:
        # Nobody listens there.
        patch.setattr(container.restock_emails, "_mailer", unreachable(container))
        assert await run_job(client, admin) == 0

    [problem] = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert "ConnectionRefusedError" in problem.getMessage()
    assert settings["calendar"]["token"] not in caplog.text
    assert "alice@example.com" not in caplog.text
    assert (await client.get(MINE, headers=alice)).json() == settings

    assert await run_job(client, admin) == 1
    assert len(await mailbox.read()) == 1


async def test_a_purchase_and_an_edit_during_the_job(
    client: httpx.AsyncClient,
    container: Container,
    alice: Headers,
    admin: Headers,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    supplements = [await add_ending(client, alice, 12, name=f"{n}") for n in range(3)]
    await change(client, alice, enabled=True)
    edits: list[asyncio.Task[httpx.Response]] = []
    mark = SqlAlchemySupplementRepository.mark_emailed

    async def mark_after_the_edits_start(
        repository: SqlAlchemySupplementRepository, *args: Any
    ) -> None:
        if not edits:
            for each in supplements:
                url = f"{API}/supplements/{each['id']}"
                body = {"dose_amount": 1}
                edits.append(asyncio.create_task(client.patch(url, json=body, headers=alice)))
                edits.append(asyncio.create_task(client.delete(url, headers=alice)))
            await asyncio.sleep(0.3)
        await mark(repository, *args)

    monkeypatch.setattr(SqlAlchemySupplementRepository, "mark_emailed", mark_after_the_edits_start)

    # Neither waits for the other forever: PostgreSQL would cancel one of them.
    await run_job(client, admin)
    assert {(await edit).status_code for edit in edits} <= {200, 204, 404}


@pytest.mark.parametrize("marked", [(True, True), (True, False), (False, True)])
async def test_the_marks_are_always_locked_in_the_same_order(
    client: httpx.AsyncClient, container: Container, alice: Headers, marked: tuple[bool, bool]
) -> None:
    """Like the supplements of a meal, whose transaction would otherwise wait for this one."""
    created = [await add_supplement(client, alice, name=f"{n}") for n in range(2)]
    # In the table, the last one of the order comes first.
    await execute(container, "DELETE FROM doses")
    await execute(container, "DELETE FROM supplements")
    owner_id = UUID(created[0]["owner_id"])
    now, unit_of_work = container.clock.now(), container.database.unit_of_work
    last, first = [
        Supplement(
            id=UUID(int=number),
            owner_id=owner_id,
            name=f"{number}",
            dose_unit=DoseUnit.CAPSULE,
            doses=(Dose(container.clock.today(), Decimal(1), 1, 7),),
            created_at=now,
            updated_at=now,
        )
        for number in (2, 1)
    ]
    for supplement in (last, first):
        async with unit_of_work() as work:
            await work.supplements.add(supplement)
            await work.commit()

    async def mark() -> None:
        async with unit_of_work() as work:
            await work.supplements.mark_emailed(
                {
                    supplement.id: now if is_marked else None
                    for supplement, is_marked in zip((last, first), marked, strict=True)
                }
            )
            await work.commit()

    async with unit_of_work() as work:
        await work.supplements.lock(first.id)
        job = asyncio.create_task(mark())
        await asyncio.sleep(0.3)
        assert not job.done()
        async with asyncio.timeout(0.5):
            await work.supplements.lock(last.id)
    await job


async def test_turning_the_e_mails_on_twice_at_once(
    client: httpx.AsyncClient, alice: Headers, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = pause_before(
        monkeypatch, "add", lambda: client.patch(MINE, json={"enabled": True}, headers=alice)
    )

    token = (await change(client, alice, enabled=True))["calendar"]["token"]

    [other] = others
    assert (await other).json()["calendar"]["token"] == token


@pytest.mark.parametrize("path", ["settings", "page", "calendar"])
async def test_a_program_that_changes_while_it_is_read(
    client: httpx.AsyncClient, container: Container, alice: Headers, admin: Headers, path: str
) -> None:
    supplement = await add_ending(client, alice, 12)
    await age_the_doses(container)
    token = (await change(client, alice, enabled=True))["calendar"]["token"]
    await run_job(client, admin)

    async def change_the_dose_and_buy() -> None:
        url = f"{API}/supplements/{supplement['id']}"
        await client.patch(url, json={"dose_amount": 1}, headers=alice)
        await buy(client, alice, supplement, ago(0), 4)

    # After the supplement with its dose, and before what was bought.
    left = before_reading(container, "restocks", change_the_dose_and_buy)
    if path == "settings":
        day = (await client.get(MINE, headers=alice)).json()["calendar"]["event"]["day"]
    elif path == "page":
        day = (await client.get(f"{API}/calendars/{token}")).json()["event"]["day"]
    else:
        seen = await client.get(f"/calendars/{token}.ics")
        [day] = re.findall("DTSTART;VALUE=DATE:(....)(..)(..)", seen.text)
        day = "-".join(day)
    assert not left
    # Neither the new purchase with the old dose, nor the opposite.
    assert day == ago(-5)
    after = (await client.get(f"{API}/calendars/{token}")).json()
    assert after["event"]["day"] == ago(-19)


@pytest.mark.parametrize("first", ["read", "change"])
async def test_a_read_and_a_new_address_wait_for_each_other(
    client: httpx.AsyncClient, alice: Headers, monkeypatch: pytest.MonkeyPatch, first: str
) -> None:
    token = (await change(client, alice, enabled=True))["calendar"]["token"]
    requests: dict[str, Callable[[], Awaitable[httpx.Response]]] = {
        "read": lambda: client.get(f"/calendars/{token}.ics"),
        "change": lambda: client.post(f"{MINE}/calendar-token", headers=alice),
    }
    start = requests.pop(first)
    [second] = requests.values()
    others = pause_before(monkeypatch, "update", second)

    assert (await start()).status_code == 200

    [other] = others
    assert (await other).status_code in (200, 404)
    # Nobody has read the new address, whichever was first.
    calendar = (await client.get(MINE, headers=alice)).json()["calendar"]
    assert calendar["token"] != token
    assert (calendar["status"], calendar["read_at"]) == ("not_added", None)


async def test_an_address_changed_while_a_calendar_reads_it(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    token = (await change(client, alice, enabled=True))["calendar"]["token"]

    async def change_the_address() -> None:
        await client.post(f"{MINE}/calendar-token", headers=alice)

    # After reading the calendar, and before writing that it was read.
    left = before_reading(container, "restock_calendars", change_the_address, nth=2)
    assert (await client.get(f"/calendars/{token}.ics")).status_code == 200
    assert not left

    calendar = (await client.get(MINE, headers=alice)).json()["calendar"]
    assert (calendar["status"], calendar["read_at"]) == ("not_added", None)


async def test_reading_a_calendar_again_and_again_writes_once_an_hour(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    token = (await change(client, alice, enabled=True))["calendar"]["token"]

    async def read_at() -> str:
        assert (await client.get(f"/calendars/{token}.ics")).status_code == 200
        return str((await client.get(f"{API}/calendars/{token}")).json()["read_at"])

    first = await read_at()
    assert await read_at() == first

    await execute(container, "UPDATE restock_calendars SET read_at = read_at - interval '1 hour'")
    assert await read_at() > first
