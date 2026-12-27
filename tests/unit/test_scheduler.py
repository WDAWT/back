"""The daily jobs start by themselves, at the right hour."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from src.config import load_settings
from src.container import Container, build_container
from src.domain.services.reminders import ReminderService
from src.domain.services.restock_emails import RestockEmailService
from src.entrypoints.api import app as api
from src.entrypoints.scheduler.jobs import create_scheduler


@pytest.fixture
def container(env: pytest.MonkeyPatch) -> Container:
    env.setenv("RESTOCK_REMINDERS_HOUR", "9")
    return build_container(load_settings(env_file=None))


@pytest.mark.parametrize(
    ("now", "next_run"),
    [
        (datetime(2027, 1, 15, 7, 59, tzinfo=UTC), datetime(2027, 1, 15, 8, tzinfo=UTC)),
        (datetime(2027, 1, 15, 8, 1, tzinfo=UTC), datetime(2027, 1, 16, 8, tzinfo=UTC)),
        # In summer, 9:00 in France is one hour earlier in UTC.
        (datetime(2027, 7, 15, 6, 59, tzinfo=UTC), datetime(2027, 7, 15, 7, tzinfo=UTC)),
    ],
    ids=["today", "tomorrow", "summer"],
)
def test_the_jobs_run_every_day_at_the_same_hour_in_france(
    container: Container, now: datetime, next_run: datetime
) -> None:
    jobs = create_scheduler(container).get_jobs()

    assert [job.trigger.get_next_fire_time(None, now) for job in jobs] == [next_run, next_run]


async def test_the_api_runs_the_jobs_even_late_and_stops_them_with_itself(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = asyncio.Queue[type]()

    async def run(service: object) -> int:
        done.put_nowait(type(service))
        return 0

    for service in (ReminderService, RestockEmailService):
        monkeypatch.setattr(service, "run", run)
    scheduler = create_scheduler(container)
    monkeypatch.setattr(api, "create_scheduler", lambda _: scheduler)
    app = api.create_app(container)

    async with app.router.lifespan_context(app):
        for job in scheduler.get_jobs():
            # As if the computer had been asleep at the planned hour.
            job.modify(next_run_time=datetime.now(UTC) - timedelta(hours=1))
        async with asyncio.timeout(2):
            ran = {await done.get(), await done.get()}
    assert ran == {ReminderService, RestockEmailService}

    # It stops at the next turn of the event loop.
    await asyncio.sleep(0)
    assert not scheduler.running
