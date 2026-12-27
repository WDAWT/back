"""What runs by itself, in the same process as the API."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler  # type: ignore[import-untyped]

from src.container import Container
from src.domain.ports.clock import PARIS


def create_scheduler(container: Container) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=PARIS)
    for run in (container.reminders.run, container.restock_emails.run):
        scheduler.add_job(
            run,
            "cron",
            hour=container.settings.restock_reminders_hour,
            # Late rather than never: by default, a job is skipped when it is one second late.
            misfire_grace_time=None,
        )
    return scheduler
