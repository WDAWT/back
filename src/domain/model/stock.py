"""How much is left of a supplement, and until when.

The rule and its examples are in docs/database.md, under "Run-out date".
"""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from src.domain.model.restock import Restock
from src.domain.model.supplement import Dose

REMINDER_NOTICE = timedelta(days=7)


@dataclass(frozen=True)
class Stock:
    # Before the intakes of today, in the unit of the supplement.
    left: Decimal
    # The first day that is not covered.
    runs_out_on: date

    def days_left(self, today: date) -> int:
        """0 or less once it has run out."""
        return (self.runs_out_on - today).days

    def needs_reminder(self, today: date) -> bool:
        return self.runs_out_on - today <= REMINDER_NOTICE


def estimate_stock(doses: Sequence[Dose], restocks: Iterable[Restock], today: date) -> Stock | None:
    """`None` without any restock. The doses go from the oldest to the current one.

    A day takes a seventh of what a week takes. Everything is therefore counted in sevenths of the
    unit, which are exact, and divided only once at the end.
    """
    purchases = sorted(restocks, key=lambda restock: restock.purchased_on)
    if not purchases:
        return None
    sevenths = Decimal(0)
    day = purchases[0].purchased_on
    for purchase in purchases:
        sevenths = _left(sevenths, doses, day, purchase.purchased_on) + purchase.quantity * 7
        day = purchase.purchased_on
    return Stock(
        left=round(_left(sevenths, doses, day, today) / 7, 3),
        runs_out_on=_run_out_date(sevenths, doses, day),
    )


def _left(sevenths: Decimal, doses: Sequence[Dose], start: date, end: date) -> Decimal:
    """What is left of the stock of `start` when the day `end` begins."""
    for dose, days in _periods(doses, start, end):
        sevenths = max(sevenths - days * dose.per_week, Decimal(0))
    return sevenths


def _run_out_date(sevenths: Decimal, doses: Sequence[Dose], start: date) -> date:
    """The last date that exists, if the stock covers even more."""
    for dose, days in _periods(doses, start, date.max):
        covered = sevenths // dose.per_week
        if covered < days:
            return start + timedelta(days=int(covered))
        sevenths -= days * dose.per_week
        start += timedelta(days=days)
    return date.max


def _periods(doses: Sequence[Dose], start: date, end: date) -> Iterator[tuple[Dose, int]]:
    """The doses from `start` to the day before `end`, each with its number of days.

    The oldest one also applies to the days before it.
    """
    changes = [dose.starts_on for dose in doses[1:]]
    for dose, change in zip(doses, [*changes, end], strict=True):
        until = min(change, end)
        if start < until:
            yield dose, (until - start).days
            start = until
