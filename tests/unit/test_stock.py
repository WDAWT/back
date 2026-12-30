"""How much is left and until when: the examples of docs/database.md, then the edge cases."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import product
from random import Random
from uuid import uuid4

import pytest

from src.domain.model.restock import Restock
from src.domain.model.stock import Stock, estimate_stock
from src.domain.model.supplement import EVERY_DAY, Dose, Weekday

DAY = timedelta(days=1)
# A Friday.
JANUARY_1 = date(2027, 1, 1)
MONDAY, TUESDAY, WEDNESDAY, _, FRIDAY, SATURDAY, SUNDAY = Weekday
THREE_DAYS = MONDAY, WEDNESDAY, FRIDAY


def january(day: int) -> date:
    return date(2027, 1, day)


def dose(
    amount: str,
    intakes: int = 1,
    on: tuple[Weekday, ...] = EVERY_DAY,
    since: date = JANUARY_1,
) -> Dose:
    return Dose(since, Decimal(amount), intakes_per_day=intakes, weekdays=on)


def bought(quantity: str, on: date = JANUARY_1) -> Restock:
    entered = datetime(2027, 6, 1, tzinfo=UTC)
    return Restock(uuid4(), uuid4(), on, Decimal(quantity), created_at=entered)


def stock(doses: list[Dose], restocks: list[Restock], today: date = JANUARY_1) -> Stock:
    estimated = estimate_stock(doses, restocks, today)
    assert estimated is not None
    return estimated


@pytest.mark.parametrize(
    ("taken", "quantity", "days"),
    [
        (dose("2", intakes=2), "120", 30),
        (dose("1", intakes=2, on=THREE_DAYS), "30", 35),
        (dose("4"), "119", 29),
        (dose("4"), "4", 1),
        (dose("4"), "3", 0),
        # In floating-point numbers, 0.9 / (0.1 * 3) is 2.9999999999999996.
        (dose("0.1", intakes=3), "0.9", 3),
        (dose("0.333", on=(FRIDAY,)), "1", 21),
    ],
)
def test_whole_days_covered_by_a_purchase(taken: Dose, quantity: str, days: int) -> None:
    assert stock([taken], [bought(quantity)]).runs_out_on == JANUARY_1 + days * DAY


def test_the_reminder_starts_one_week_before_the_end() -> None:
    estimated = stock([dose("2", intakes=2)], [bought("120")])

    assert estimated.runs_out_on == january(31)
    assert not estimated.needs_reminder(january(23))
    assert estimated.needs_reminder(january(24))
    assert estimated.needs_reminder(january(26))
    assert estimated.needs_reminder(date(2027, 3, 1))


def test_less_than_a_week_of_stock_needs_a_reminder_at_once() -> None:
    estimated = stock([dose("4")], [bought("20")])

    assert estimated == Stock(Decimal(20), runs_out_on=january(6))
    assert estimated.needs_reminder(JANUARY_1)


def test_without_any_restock() -> None:
    assert estimate_stock([dose("4")], [], JANUARY_1) is None


@pytest.mark.parametrize(
    ("today", "left"),
    [
        (january(1), 122),
        (january(2), 118),
        (january(30), 6),
        # Not enough for a whole day: the two last ones go with the intakes of this day.
        (january(31), 2),
        (date(2027, 2, 1), 0),
        (date(2028, 1, 1), 0),
    ],
)
def test_the_stock_goes_down_every_day_and_stops_at_zero(today: date, left: int) -> None:
    assert stock([dose("4")], [bought("122")], today) == Stock(Decimal(left), january(31))


def test_only_the_chosen_days_take_something() -> None:
    three_days_a_week = [dose("1", intakes=2, on=THREE_DAYS)]

    left = [stock(three_days_a_week, [bought("30")], january(day)).left for day in range(1, 10)]

    # Friday 1, Monday 4, Wednesday 6 and Friday 8, each one seen the day after.
    assert left == [30, 28, 28, 28, 26, 26, 24, 24, 22]


@pytest.mark.parametrize(
    ("quantity", "day"),
    [("0.5", 1), ("1", 4), ("2", 6), ("2.5", 6), ("3", 8), ("4", 11), ("6", 15), ("12", 29)],
)
def test_it_runs_out_on_a_day_it_is_taken(quantity: str, day: int) -> None:
    assert stock([dose("1", on=THREE_DAYS)], [bought(quantity)]).runs_out_on == january(day)


def test_a_purchase_on_a_day_off() -> None:
    on_sundays = [dose("1", on=(SUNDAY,))]
    saturday = january(2)

    assert stock(on_sundays, [bought("0.5", saturday)], saturday).runs_out_on == january(3)
    assert stock(on_sundays, [bought("1", saturday)], saturday).runs_out_on == january(10)
    # What was not enough goes with the intakes of that day, and nothing on the next days.
    assert stock(on_sundays, [bought("1.5", saturday)], january(4)).left == Decimal("0.5")
    assert stock(on_sundays, [bought("1.5", saturday)], january(11)).left == 0


def test_other_days_only_count_from_the_change() -> None:
    """As many days each week, but not the same ones."""
    doses = [dose("1", on=(MONDAY, TUESDAY)), dose("1", on=(TUESDAY, SATURDAY), since=january(12))]

    estimated = stock(doses, [bought("6")], today=january(17))

    # Monday 4, Tuesday 5, Monday 11, then Tuesday 12, Saturday 16 and Tuesday 19.
    assert estimated == Stock(Decimal(1), runs_out_on=january(23))


def test_what_is_left_is_added_to_the_next_purchase() -> None:
    restocks = [bought("120"), bought("120", on=january(24))]

    estimated = stock([dose("4")], restocks, today=january(24))

    assert estimated == Stock(Decimal(148), runs_out_on=date(2027, 3, 2))


def test_days_without_stock_are_not_owed_to_the_next_purchase() -> None:
    restocks = [bought("40"), bought("40", on=january(21))]

    assert stock([dose("4")], restocks, today=january(22)) == Stock(Decimal(36), january(31))


def test_a_new_dose_only_counts_from_its_first_day() -> None:
    doses = [dose("20"), dose("5", since=january(8))]

    estimated = stock(doses, [bought("500")], today=january(8))

    assert estimated == Stock(Decimal(360), runs_out_on=date(2027, 3, 21))


def test_a_lower_dose_uses_what_was_not_enough_for_the_previous_one() -> None:
    doses = [dose("4"), dose("1", since=january(8))]

    assert stock(doses, [bought("30")], today=january(8)) == Stock(Decimal(2), january(10))


def test_a_lower_dose_after_the_end_does_not_move_it() -> None:
    doses = [dose("4"), dose("1", since=january(20))]

    assert stock(doses, [bought("41")], today=january(20)) == Stock(Decimal(0), january(11))


def test_the_first_dose_also_applies_to_the_days_before_it() -> None:
    doses = [dose("4", since=january(11)), dose("1", since=january(16))]

    assert stock(doses, [bought("80")], today=january(16)) == Stock(Decimal(20), date(2027, 2, 5))


def test_a_purchase_entered_late_counts_from_its_own_date() -> None:
    latest, forgotten = bought("40", on=january(9)), bought("40")

    before = stock([dose("4")], [latest], today=january(9))
    after = stock([dose("4")], [latest, forgotten], today=january(9))

    assert before == Stock(Decimal(40), january(19))
    assert after == Stock(Decimal(48), january(21))


def test_dates_that_no_calendar_holds() -> None:
    forever = stock([dose("0.001", on=(SUNDAY,))], [bought("9999999.999")])
    long_ago = stock([dose("4")], [bought("4", on=date.min)])

    assert forever.runs_out_on == date.max
    assert not forever.needs_reminder(JANUARY_1)
    assert long_ago == Stock(Decimal(0), date.min + DAY)
    assert long_ago.needs_reminder(JANUARY_1)


DOSES = [
    [dose("4")],
    [dose("1.5", intakes=2, on=(TUESDAY, WEDNESDAY, SUNDAY))],
    [dose("4", since=january(15))],
    [dose("4"), dose("0.5", on=THREE_DAYS, since=january(10)), dose("6", since=january(20))],
    [dose("0.7", since=january(5)), dose("3", intakes=3, since=january(6))],
]
RESTOCKS = [
    [bought("30")],
    [bought("0.5"), bought("90.25", on=january(18))],
    [bought("60", on=january(12)), bought("20", on=january(3)), bought("20", on=january(3))],
    [bought("10"), bought("10", on=january(10)), bought("10", on=january(20))],
]


def check_day_by_day(doses: list[Dose], restocks: list[Restock]) -> None:
    """Compares with the plainest way to count: one day after the other, without any shortcut."""
    last_purchase = max(restock.purchased_on for restock in restocks)
    left, day = Decimal(0), min(restock.purchased_on for restock in restocks)
    expected: dict[date, Decimal] = {}
    runs_out_on = None
    while runs_out_on is None or day <= runs_out_on:
        left += sum(each.quantity for each in restocks if each.purchased_on == day)
        expected[day] = left
        current = next((each for each in reversed(doses) if each.starts_on <= day), doses[0])
        if day.isoweekday() in {ISO_NUMBERS[each] for each in current.weekdays}:
            taken = current.amount * current.intakes_per_day
            if runs_out_on is None and day >= last_purchase and left < taken:
                runs_out_on = day
            left = max(left - taken, Decimal(0))
        day += DAY

    for today in (each for each in expected if each >= max(last_purchase, doses[-1].starts_on)):
        assert stock(doses, restocks, today) == Stock(expected[today], runs_out_on)


ISO_NUMBERS = {
    "monday": 1,
    "tuesday": 2,
    "wednesday": 3,
    "thursday": 4,
    "friday": 5,
    "saturday": 6,
    "sunday": 7,
}


@pytest.mark.parametrize(("doses", "restocks"), list(product(DOSES, RESTOCKS)))
def test_the_same_result_as_counting_day_by_day(doses: list[Dose], restocks: list[Restock]) -> None:
    check_day_by_day(doses, restocks)


@pytest.mark.parametrize("seed", range(200))
def test_the_same_result_whatever_the_days(seed: int) -> None:
    chance = Random(seed)  # noqa: S311

    def some_day() -> date:
        return january(1) + chance.randrange(60) * DAY

    # One dose for each day at most, like in the database.
    doses = [
        Dose(
            since,
            Decimal(chance.randint(1, 4000)) / 1000,
            intakes_per_day=chance.randint(1, 3),
            weekdays=tuple(each for each in Weekday if chance.random() < 0.5) or (SUNDAY,),
        )
        for since in sorted({some_day() for _ in range(chance.randint(1, 4))})
    ]
    restocks = [
        bought(f"{chance.randint(1, 90_000) / 1000}", on=some_day())
        for _ in range(chance.randint(1, 4))
    ]

    check_day_by_day(doses, restocks)
