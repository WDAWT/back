"""What the site tells its users, in French."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID, uuid4

from src.domain.model.page import Page
from src.domain.model.stock import Stock
from src.domain.model.supplement import Supplement

MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


@dataclass(frozen=True)
class Notification:
    id: UUID
    user_id: UUID
    title: str
    description: str
    created_at: datetime
    supplement_id: UUID | None = None
    # Empty while it is unread.
    read_at: datetime | None = None


@dataclass(frozen=True)
class Inbox(Page[tuple[Notification, Supplement | None]]):
    """A page of notifications, each with the supplement it is about."""

    # On all the pages, and whatever the filter.
    unread: int


def restock_reminder(supplement: Supplement, stock: Stock, now: datetime) -> Notification:
    """The text stays true once the date is past."""
    return Notification(
        id=uuid4(),
        user_id=supplement.owner_id,
        supplement_id=supplement.id,
        # The name comes first: after "de", some would need an apostrophe.
        title=f"{supplement.name}\N{NO-BREAK SPACE}: pense à en racheter",
        description=(
            "D'après tes achats et ta dose, la rupture de stock est estimée"
            f" au {_in_french(stock.runs_out_on)}."
        ),
        created_at=now,
    )


def _in_french(day: date) -> str:
    number = "1er" if day.day == 1 else day.day
    return f"{number} {MONTHS[day.month - 1]} {day.year}"
