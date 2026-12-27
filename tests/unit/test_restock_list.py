"""What there is to buy again, and the day the calendar says it."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from src.domain.exceptions import InvalidThresholdError
from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus, RestockCalendar
from src.domain.model.restock_list import (
    RestockEvent,
    ToBuy,
    bought_again,
    check_threshold,
    restock_event,
    restock_list,
)
from src.domain.model.stock import Stock
from src.domain.model.supplement import Supplement
from tests.unit.helpers import ALICE, a_supplement

TODAY = date(2027, 1, 15)
NOW = datetime(2027, 1, 15, 7, tzinfo=UTC)
DAY = timedelta(days=1)


def ending(
    name: str, days_left: int, emailed_at: datetime | None = None
) -> tuple[Supplement, Stock]:
    return (
        replace(a_supplement(ALICE, name), restock_emailed_at=emailed_at),
        Stock(left=Decimal(max(days_left, 0)), runs_out_on=TODAY + days_left * DAY),
    )


def to_buy(*program: tuple[str, int, datetime | None]) -> list[ToBuy]:
    return restock_list([ending(*each) for each in program], 365, TODAY)


@pytest.mark.parametrize(
    ("days_left", "listed"), [(31, False), (30, True), (0, True), (-30, True), (-31, False)]
)
def test_from_the_threshold_to_a_month_without_any(days_left: int, listed: bool) -> None:
    items = restock_list([ending("Zinc", days_left)], 30, TODAY)

    assert [item.days_left for item in items] == [days_left] * listed


def test_the_most_urgent_comes_first_and_what_was_never_bought_is_left_out() -> None:
    program = [ending("Whey", 20), ending("Zinc", -2), (a_supplement(ALICE, "New"), None)]

    items = restock_list([*program, ending("Iron", 3)], 30, TODAY)

    assert [item.supplement.name for item in items] == ["Zinc", "Iron", "Whey"]
    assert items[0].runs_out_on == TODAY - 2 * DAY


def test_only_what_an_e_mail_said_to_buy_can_be_bought_again() -> None:
    program = [
        ending("Said, above", 31, NOW),
        ending("Said, below", 30, NOW),
        ending("Never said", 31),
        (replace(a_supplement(ALICE, "Without purchase"), restock_emailed_at=NOW), None),
    ]

    assert [each.name for each in bought_again(program, 30, TODAY)] == ["Said, above"]


@pytest.mark.parametrize("days", [7, 366, -30])
def test_a_threshold_out_of_range_is_refused(days: int) -> None:
    with pytest.raises(InvalidThresholdError):
        check_threshold(days)


@pytest.mark.parametrize("days", [8, 30, 365])
def test_the_limits_of_the_threshold_are_accepted(days: int) -> None:
    check_threshold(days)


def test_the_event_is_a_week_before_the_first_one_runs_out() -> None:
    event = restock_event(to_buy(("Whey", 30, NOW), ("Zinc", 15, NOW)))

    assert event is not None
    assert event.day == TODAY + 8 * DAY
    assert [item.supplement.name for item in event.items] == ["Zinc", "Whey"]


@pytest.mark.parametrize(
    ("days_left", "expected"),
    [(9, 2), (8, 1), (7, 1), (0, 1), (-20, 1)],
    ids=["later", "tomorrow", "today becomes tomorrow", "out", "long out"],
)
def test_the_event_is_never_before_the_day_after_the_e_mail(days_left: int, expected: int) -> None:
    event = restock_event(to_buy(("Zinc", days_left, NOW)))

    assert event is not None
    assert event.day == TODAY + expected * DAY


def test_the_event_stays_where_it_is_the_following_days() -> None:
    event = restock_event(to_buy(("Zinc", -3, NOW - 5 * DAY), ("Whey", 20, NOW - 9 * DAY)))

    assert event is not None
    assert event.day == TODAY - 4 * DAY


def test_the_day_of_the_e_mail_is_the_one_in_france() -> None:
    # Already the 15th in Paris.
    event = restock_event(to_buy(("Zinc", 0, datetime(2027, 1, 14, 23, 30, tzinfo=UTC))))

    assert event is not None
    assert event.day == date(2027, 1, 16)


def test_the_calendar_never_says_it_before_an_e_mail() -> None:
    assert restock_event([]) is None
    assert restock_event(to_buy(("Zinc", 5, None))) is None

    event = restock_event(to_buy(("Zinc", 5, None), ("Whey", 20, NOW)))
    assert event is not None
    assert [item.supplement.name for item in event.items] == ["Whey"]
    assert event.day == TODAY + 13 * DAY


@pytest.mark.parametrize(
    ("read_at", "file_day", "event_day", "status"),
    [
        (None, None, TODAY, CalendarStatus.NOT_ADDED),
        (NOW, None, TODAY, CalendarStatus.CONNECTED),
        (NOW - 14 * DAY + timedelta(seconds=1), None, None, CalendarStatus.CONNECTED),
        (NOW - 14 * DAY, None, TODAY, CalendarStatus.NOT_ADDED),
        # The address wins: it updates by itself, whatever the file says.
        (NOW - DAY, TODAY - DAY, TODAY, CalendarStatus.CONNECTED),
        (NOW - 14 * DAY, TODAY, TODAY, CalendarStatus.FILE_ADDED),
        (None, TODAY - DAY, TODAY, CalendarStatus.FILE_OUTDATED),
        # Everything was bought: the event that they added is one too many.
        (None, TODAY, None, CalendarStatus.FILE_OUTDATED),
    ],
)
def test_what_the_user_has_in_their_calendar(
    read_at: datetime | None,
    file_day: date | None,
    event_day: date | None,
    status: CalendarStatus,
) -> None:
    calendar = RestockCalendar(ALICE.id, "secret", NOW, read_at=read_at, file_date=file_day)

    event = None if event_day is None else RestockEvent(event_day, ())
    assert calendar.status(event, NOW) is status


def test_the_secret_address_is_not_written_by_accident() -> None:
    calendar = RestockCalendar(ALICE.id, "secret", NOW)

    assert "secret" not in repr(calendar)
    assert "secret" not in repr(calendar.view([], Language.FRENCH, NOW))
