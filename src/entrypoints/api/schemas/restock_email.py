from datetime import date, datetime
from typing import Self

from pydantic import MISSING, BaseModel, Field

from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus, CalendarView
from src.domain.model.restock_email import RestockEmailSettings
from src.domain.model.restock_list import RestockEvent
from src.entrypoints.api.schemas.base import RequestBody

ENABLED = "Whether an e-mail tells you when it is time to buy a supplement again"
THRESHOLD = (
    "From 8 to 365. A supplement is to buy again when it runs out in this many days, or fewer"
)
LANGUAGE = "Language of these e-mails and of the calendar"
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


class MyCalendarResponse(CalendarResponse):
    token: str = Field(
        description="The secret part of the address that a calendar reads,"
        " `/calendars/{token}.ics` on this server"
    )

    @classmethod
    def of(cls, view: CalendarView) -> Self:
        return cls(
            token=view.calendar.token,
            status=view.status,
            read_at=view.calendar.read_at,
            file_day=view.calendar.file_date,
            event=view.event and EventResponse.of(view.event),
        )


class RestockEmailsResponse(BaseModel):
    enabled: bool = Field(description=ENABLED)
    threshold_days: int = Field(description=THRESHOLD)
    language: Language = Field(description=LANGUAGE)
    next_email_count: int = Field(
        description="How many supplements are below the threshold today, if the e-mail of the next"
        " morning has something new to say. Otherwise 0"
    )
    calendar: MyCalendarResponse | None = Field(
        description="`null` until you turn the e-mails on for the first time"
    )

    @classmethod
    def of(cls, settings: RestockEmailSettings) -> Self:
        return cls(
            enabled=settings.enabled,
            threshold_days=settings.threshold_days,
            language=settings.language,
            next_email_count=settings.next_email_count,
            calendar=settings.calendar and MyCalendarResponse.of(settings.calendar),
        )


class EditRestockEmailsRequest(RequestBody):
    enabled: bool | MISSING = Field(default=MISSING, description=ENABLED, examples=[True])
    threshold_days: int | MISSING = Field(default=MISSING, description=THRESHOLD, examples=[30])
    language: Language | MISSING = Field(default=MISSING, description=LANGUAGE)


class RestockEmailsJobResponse(BaseModel):
    sent: int = Field(description="Number of e-mails sent, for all the users")
