"""How much is left of a supplement, and until when.

The rule and its examples are in docs/database.md, under "Run-out date".
"""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import islice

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

    A day takes something only when it is one of the days of its dose.
    """
    purchases = sorted(restocks, key=lambda restock: restock.purchased_on)
    if not purchases:
        return None
    left = Decimal(0)
    day = purchases[0].purchased_on
    for purchase in purchases:
        left = _left(left, doses, day, purchase.purchased_on) + purchase.quantity
        day = purchase.purchased_on
    return Stock(left=_left(left, doses, day, today), runs_out_on=_run_out_date(left, doses, day))


def _left(left: Decimal, doses: Sequence[Dose], start: date, end: date) -> Decimal:
    """What is left of the stock of `start` when the day `end` begins."""
    for dose, since, days in _periods(doses, start, end):
        left = max(left - _days_taken(dose, since, days) * dose.per_day, Decimal(0))
    return left


def _run_out_date(left: Decimal, doses: Sequence[Dose], start: date) -> date:
    """The last date that exists, if the stock covers even more."""
    for dose, since, days in _periods(doses, start, date.max):
        covered = int(left // dose.per_day)
        taken = _days_taken(dose, since, days)
        if covered < taken:
            # Whole weeks first: a stock can last for centuries.
            weeks, more = divmod(covered, len(dose.weekdays))
            following = (since + timedelta(weeks=weeks, days=n) for n in range(7))
            return next(islice(filter(dose.is_taken_on, following), more, None))
        left -= taken * dose.per_day
    return date.max


def _days_taken(dose: Dose, start: date, days: int) -> int:
    """How many of these days the dose is taken on."""
    weeks, more = divmod(days, 7)
    rest = sum(dose.is_taken_on(start + timedelta(days=n)) for n in range(more))
    return weeks * len(dose.weekdays) + rest


def _periods(doses: Sequence[Dose], start: date, end: date) -> Iterator[tuple[Dose, date, int]]:
    """The doses from `start` to the day before `end`, each with its first day and how many it has.

    The oldest one also applies to the days before it.
    """
    changes = [dose.starts_on for dose in doses[1:]]
    for dose, change in zip(doses, [*changes, end], strict=True):
        until = min(change, end)
        if start < until:
            yield dose, start, (until - start).days
            start = until
