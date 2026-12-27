"""The e-mail that says what to buy again, and the settings of these e-mails."""

from dataclasses import dataclass, field
from datetime import date
from typing import TypedDict

from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus, CalendarView
from src.domain.model.restock_list import RestockEvent, ToBuy

# Of the 100 e-mails a day of the site. The rest is kept for the links, which cannot wait.
MAX_DAILY_RESTOCK_EMAILS = 40


@dataclass(frozen=True)
class RestockEmail:
    to: str = field(repr=False)
    username: str
    language: Language
    threshold_days: int
    # With everything there is to buy, the most urgent first.
    event: RestockEvent
    # Those that no e-mail had said yet.
    new: tuple[ToBuy, ...]
    calendar_status: CalendarStatus
    # The day of the event that the user added with a file.
    file_date: date | None
    # Holds the secret address of the calendar.
    calendar_url: str = field(repr=False)
    program_url: str
    settings_url: str


@dataclass(frozen=True)
class RestockEmailSettings:
    enabled: bool
    threshold_days: int
    language: Language
    # How many supplements are below the threshold today, if no e-mail has said one of them yet.
    next_email_count: int
    # Missing until the e-mails are turned on for the first time.
    calendar: CalendarView | None


class RestockEmailChanges(TypedDict, total=False):
    """What users edit in these settings. A missing key changes nothing."""

    enabled: bool
    threshold_days: int
    language: Language
