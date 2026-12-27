"""The calendar of each user: the address where Apple Calendar or Outlook reads their restocks."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import UUID

from src.domain.model.email import Language
from src.domain.model.restock_list import RestockEvent, ToBuy, restock_event

# Outlook sometimes waits more than a day between two reads, and a phone can stay off on holiday.
CONNECTED_FOR = timedelta(days=14)
# Writing each read would be useless work: some calendars come back every few minutes.
READ_PRECISION = timedelta(hours=1)


class CalendarStatus(StrEnum):
    """What the user has in their own calendar, as far as the site can tell."""

    NOT_ADDED = "not_added"
    # It reads the address by itself, so the event is always right.
    CONNECTED = "connected"
    # They added the file, which does not change any more. Its day is right, then it is not.
    FILE_ADDED = "file_added"
    FILE_OUTDATED = "file_outdated"


@dataclass(frozen=True)
class RestockCalendar:
    user_id: UUID
    # The secret part of the address. Kept out of repr(), which can end up in logs.
    token: str = field(repr=False)
    created_at: datetime
    # The last time that a calendar read the address.
    read_at: datetime | None = None
    # The day of the event in the last file downloaded.
    file_date: date | None = None

    def status(self, event: RestockEvent | None, now: datetime) -> CalendarStatus:
        if self.read_at is not None and now - self.read_at < CONNECTED_FOR:
            return CalendarStatus.CONNECTED
        if self.file_date is None:
            return CalendarStatus.NOT_ADDED
        if event is None or event.day != self.file_date:
            return CalendarStatus.FILE_OUTDATED
        return CalendarStatus.FILE_ADDED

    def view(self, items: Sequence[ToBuy], language: Language, now: datetime) -> CalendarView:
        event = restock_event(items)
        return CalendarView(self, self.status(event, now), language, event)

    def must_note_read(self, now: datetime) -> bool:
        return self.read_at is None or now - self.read_at >= READ_PRECISION


@dataclass(frozen=True)
class CalendarView:
    """A calendar with what it says at this moment."""

    calendar: RestockCalendar
    status: CalendarStatus
    language: Language
    # Missing when there is nothing to buy, or when the e-mails are off.
    event: RestockEvent | None
