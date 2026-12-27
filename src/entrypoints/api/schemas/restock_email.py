from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, Field

from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus, CalendarView
from src.domain.model.restock_list import RestockEvent

STATUS = (
    "`connected`: a calendar read the address in the last 14 days, so it updates by itself."
    " `file_added`: the last file downloaded has the right day. `file_outdated`: it does not any"
    " more, or there is nothing left to buy. `not_added`: none of these."
)


class EventResponse(BaseModel):
    day: date = Field(description="The event lasts the whole day")
    supplements: list[str] = Field(description="The names, the most urgent first")

    @classmethod
    def of(cls, event: RestockEvent) -> Self:
        return cls(day=event.day, supplements=[item.supplement.name for item in event.items])


class CalendarResponse(BaseModel):
    status: CalendarStatus = Field(description=STATUS)
    read_at: datetime | None = Field(
        description="When a calendar last read the address, to the nearest hour"
    )
    file_day: date | None = Field(description="Day of the event in the last file downloaded")
    event: EventResponse | None = Field(
        description="What the e-mails have already said to buy. `null` without any, or when they"
        " are off"
    )


class SharedCalendarResponse(CalendarResponse):
    language: Language

    @classmethod
    def of(cls, view: CalendarView) -> Self:
        return cls(
            language=view.language,
            status=view.status,
            read_at=view.calendar.read_at,
            file_day=view.calendar.file_date,
            event=view.event and EventResponse.of(view.event),
        )
