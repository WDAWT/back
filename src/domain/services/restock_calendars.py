"""What a calendar shows to those who have its secret address, without logging in."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime

from src.domain.exceptions import NotFoundError
from src.domain.model.restock_calendar import CalendarView, RestockCalendar
from src.domain.model.restock_list import RestockEvent, ToBuy, restock_list
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.restocks import read_program


class RestockCalendarService:
    """The token is the only key: whoever has it reads what to buy, and nothing else."""

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def view(self, token: str) -> CalendarView:
        async with self._unit_of_work() as work:
            await work.snapshot()
            calendar = await work.restock_calendars.get_by_token(token)
            user = None if calendar is None else await work.users.get(calendar.user_id)
            if calendar is None or user is None:
                raise NotFoundError("Calendar not found")
            items = await read_restock_list(work, user, self._clock.today())
            return calendar.view(items, user.language, self._clock.now())

    async def read(self, token: str) -> CalendarView:
        """For a calendar that reads the address by itself, again and again."""
        view = await self.view(token)
        now = self._clock.now()
        if view.calendar.must_note_read(now):
            await self._note(view.calendar, read_at=now)
        return view

    async def download(self, token: str) -> tuple[CalendarView, RestockEvent]:
        """For a user who adds this event only. It will not follow the purchases."""
        view = await self.view(token)
        if view.event is None:
            raise NotFoundError("There is nothing to buy for now.")
        await self._note(view.calendar, file_date=view.event.day)
        return view, view.event

    async def _note(
        self,
        calendar: RestockCalendar,
        *,
        read_at: datetime | None = None,
        file_date: date | None = None,
    ) -> None:
        async with self._unit_of_work() as work:
            current = await work.restock_calendars.lock(calendar.user_id)
            # Unless the address has just changed: nobody has read the new one.
            if current.token == calendar.token:
                await work.restock_calendars.update(
                    replace(
                        current,
                        read_at=read_at or current.read_at,
                        file_date=file_date or current.file_date,
                    )
                )
                await work.commit()


async def read_restock_list(work: UnitOfWork, user: User, today: date) -> list[ToBuy]:
    """Nothing while the e-mails are off: the calendar then empties by itself."""
    if not user.restock_emails_enabled:
        return []
    return restock_list(await read_program(work, user.id, today), user.restock_email_days, today)
