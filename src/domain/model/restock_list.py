"""What a user has to buy again, and the day their calendar says it.

The rules and an example are in docs/database.md, under "Restock e-mails".
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from src.domain.exceptions import InvalidThresholdError
from src.domain.model.stock import Stock
from src.domain.model.supplement import Supplement
from src.domain.ports.clock import day_in_france

MIN_THRESHOLD, DEFAULT_THRESHOLD, MAX_THRESHOLD = 8, 30, 365
# In days. Whoever has been out of stock for longer has stopped taking it.
FORGOTTEN_AFTER = 30
EVENT_NOTICE = timedelta(days=7)
DAY = timedelta(days=1)


@dataclass(frozen=True)
class ToBuy:
    """A supplement at the threshold of its owner, or below it."""

    supplement: Supplement
    # The first day that is not covered.
    runs_out_on: date
    # 0 or less once it has run out.
    days_left: int
    # Empty until an e-mail says to buy it.
    emailed_at: datetime | None


@dataclass(frozen=True)
class RestockEvent:
    """What the calendar shows, all day long. There is one at a time."""

    day: date
    items: tuple[ToBuy, ...]


def check_threshold(days: int) -> None:
    if not MIN_THRESHOLD <= days <= MAX_THRESHOLD:
        raise InvalidThresholdError(
            f"The threshold must be from {MIN_THRESHOLD} to {MAX_THRESHOLD} days."
        )


def restock_list(
    program: Iterable[tuple[Supplement, Stock | None]], threshold: int, today: date
) -> list[ToBuy]:
    """The most urgent first. A supplement that was never bought has no stock, and is left out."""
    items = [
        ToBuy(
            supplement=supplement,
            runs_out_on=stock.runs_out_on,
            days_left=stock.days_left(today),
            emailed_at=supplement.restock_emailed_at,
        )
        for supplement, stock in program
        if stock is not None
    ]
    return sorted(
        (item for item in items if -FORGOTTEN_AFTER <= item.days_left <= threshold),
        key=lambda item: item.runs_out_on,
    )


def bought_again(
    program: Iterable[tuple[Supplement, Stock | None]], threshold: int, today: date
) -> list[Supplement]:
    """Those that an e-mail said to buy, and that are above the threshold since then."""
    return [
        supplement
        for supplement, stock in program
        if supplement.restock_emailed_at is not None
        and stock is not None
        and stock.days_left(today) > threshold
    ]


def restock_event(items: Sequence[ToBuy]) -> RestockEvent | None:
    """Only about what an e-mail has already said, so that the calendar never says it first.

    Seven days before the first of them runs out, and the day after the last e-mail at the earliest:
    an event in the past would warn nobody.
    """
    said = [(item, item.emailed_at) for item in items if item.emailed_at is not None]
    if not said:
        return None
    return RestockEvent(
        day=max(
            min(item.runs_out_on for item, _ in said) - EVENT_NOTICE,
            max(day_in_france(emailed_at) for _, emailed_at in said) + DAY,
        ),
        items=tuple(item for item, _ in said),
    )
