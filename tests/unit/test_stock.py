"""How much is left and until when: the examples of docs/database.md, then the edge cases."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from itertools import product
from uuid import uuid4

import pytest

from src.domain.model.restock import Restock
from src.domain.model.stock import Stock, estimate_stock
from src.domain.model.supplement import Dose

DAY = timedelta(days=1)
JANUARY_1 = date(2027, 1, 1)


def january(day: int) -> date:
    return date(2027, 1, day)


def dose(amount: str, intakes: int = 1, days: int = 7, since: date = JANUARY_1) -> Dose:
    return Dose(since, Decimal(amount), intakes_per_day=intakes, days_per_week=days)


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
        (dose("1", intakes=2, days=3), "30", 35),
        (dose("4"), "119", 29),
        (dose("4"), "4", 1),
        (dose("4"), "3", 0),
        # In floating-point numbers, 0.9 / (0.1 * 3) is 2.9999999999999996.
        (dose("0.1", intakes=3), "0.9", 3),
        (dose("0.333", days=1), "1", 21),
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


def test_a_day_counts_for_a_seventh_of_its_week() -> None:
    three_days_a_week = [dose("1", intakes=2, days=3)]

    assert stock(three_days_a_week, [bought("30")], january(2)).left == Decimal("29.143")
    assert stock(three_days_a_week, [bought("30")], january(8)).left == 24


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
    forever = stock([dose("0.001", days=1)], [bought("9999999.999")])
    long_ago = stock([dose("4")], [bought("4", on=date.min)])

    assert forever.runs_out_on == date.max
    assert not forever.needs_reminder(JANUARY_1)
    assert long_ago == Stock(Decimal(0), date.min + DAY)
    assert long_ago.needs_reminder(JANUARY_1)


DOSES = [
    [dose("4")],
    [dose("1.5", intakes=2, days=5)],
    [dose("4", since=january(15))],
    [dose("4"), dose("0.5", days=3, since=january(10)), dose("6", since=january(20))],
    [dose("0.7", since=january(5)), dose("3", intakes=3, since=january(6))],
]
RESTOCKS = [
    [bought("30")],
    [bought("0.5"), bought("90.25", on=january(18))],
    [bought("60", on=january(12)), bought("20", on=january(3)), bought("20", on=january(3))],
    [bought("10"), bought("10", on=january(10)), bought("10", on=january(20))],
]


@pytest.mark.parametrize(("doses", "restocks"), list(product(DOSES, RESTOCKS)))
def test_the_same_result_as_counting_day_by_day(doses: list[Dose], restocks: list[Restock]) -> None:
    last_purchase = max(restock.purchased_on for restock in restocks)
    left, day = Fraction(0), JANUARY_1
    expected: dict[date, Fraction] = {}
    runs_out_on = None
    while runs_out_on is None or day <= runs_out_on:
        left += sum(Fraction(each.quantity) for each in restocks if each.purchased_on == day)
        expected[day] = left
        current = next((each for each in reversed(doses) if each.starts_on <= day), doses[0])
        taken = Fraction(current.amount) * current.intakes_per_day * current.days_per_week / 7
        if runs_out_on is None and day >= last_purchase and left < taken:
            runs_out_on = day
        left = max(left - taken, Fraction(0))
        day += DAY

    for today in (each for each in expected if each >= max(last_purchase, doses[-1].starts_on)):
        estimated = stock(doses, restocks, today)
        assert estimated.runs_out_on == runs_out_on
        assert abs(Fraction(estimated.left) - expected[today]) <= Fraction(1, 2000)
