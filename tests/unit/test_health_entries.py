"""Rules on the health entries: what is filled in, when, and who reads it."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from src.domain.exceptions import (
    DomainError,
    EmptyHealthEntryError,
    ForbiddenError,
    HealthEntryExistsError,
    HealthPeriodClosedError,
    HealthPrivateError,
    InvalidInputError,
    NotFoundError,
)
from src.domain.model.health_entry import (
    HealthAnswers,
    HealthEntry,
    HealthPeriod,
    OpenPeriod,
    open_periods,
)
from src.domain.model.page import Page
from src.domain.model.user import HealthFrequency, User
from src.domain.services.health_entries import HealthEntryService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, CREATED

DAILY, WEEKLY = HealthFrequency.DAILY, HealthFrequency.WEEKLY
DAY, WEEK = HealthPeriod.DAY, HealthPeriod.WEEK
# Both clocks of these tests: Friday, January 15, 2027.
TODAY, MONDAY = date(2027, 1, 15), date(2027, 1, 11)
# Every answer of the form.
COMPLETE: HealthAnswers = {
    "weight_kg": Decimal("72.4"),
    "sleep_minutes": 440,
    "sleep_quality": 7,
    "digestion_quality": 8,
    "stress_level": 3,
    "pain_level": 1,
    "fatigue_level": 4,
    "has_soreness": True,
    "soreness_areas": "Jambes, bas du dos",
    "notes": "Réveil à 6 h.",
}


def an_entry(
    owner: User = ALICE,
    period: HealthPeriod = DAY,
    starts_on: date = TODAY,
    **answers: Any,
) -> HealthEntry:
    return HealthEntry(
        id=uuid4(),
        owner_id=owner.id,
        period=period,
        starts_on=starts_on,
        created_at=CREATED,
        updated_at=CREATED,
        **answers or COMPLETE,
    )


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def health(work: InMemoryUnitOfWork, clock: FakeClock) -> HealthEntryService:
    return HealthEntryService(lambda: work, clock)


def save(work: InMemoryUnitOfWork, *entries: HealthEntry) -> None:
    work.saved_health_entries |= {entry.id: entry for entry in entries}


def set_up(work: InMemoryUnitOfWork, user: User, **settings: Any) -> User:
    """Changes the settings of this user, and returns them as they are now."""
    work.saved_users[user.id] = replace(user, **settings)
    return work.saved_users[user.id]


@pytest.mark.parametrize(
    "answers",
    [
        COMPLETE,
        # The two ends of each scale.
        {"weight_kg": Decimal("0.001")},
        {"weight_kg": Decimal(500)},
        {"sleep_minutes": 0},
        {"sleep_minutes": 1440},
        {"sleep_quality": 0, "digestion_quality": 0, "stress_level": 0},
        {"pain_level": 10, "fatigue_level": 10},
        # One answer is enough, and "no" is an answer.
        {"has_soreness": False},
        {"has_soreness": True},
        {"notes": "Tired"},
        {"notes": "n" * 2000, "has_soreness": True, "soreness_areas": "a" * 500},
    ],
)
def test_valid_answers_stay_as_they_are(answers: dict[str, Any]) -> None:
    entry = an_entry(**answers)

    assert entry.cleaned() == entry


@pytest.mark.parametrize(
    ("answers", "error"),
    [
        ({"notes": None}, EmptyHealthEntryError),
        ({"notes": "  \n"}, EmptyHealthEntryError),
        ({"soreness_areas": " "}, EmptyHealthEntryError),
        *(
            ({"weight_kg": Decimal(weight)}, InvalidInputError)
            for weight in ("0", "-1", "500.001", "72.0001", "1e999999", "1e-999999")
        ),
        ({"sleep_minutes": -1}, InvalidInputError),
        ({"sleep_minutes": 1441}, InvalidInputError),
        *(
            ({name: score}, InvalidInputError)
            for name in (
                *("sleep_quality", "digestion_quality"),
                *("stress_level", "pain_level", "fatigue_level"),
            )
            for score in (-1, 11, 10**30)
        ),
        ({"soreness_areas": "Legs"}, InvalidInputError),
        ({"has_soreness": False, "soreness_areas": "Legs"}, InvalidInputError),
        ({"has_soreness": True, "soreness_areas": "a" * 501}, InvalidInputError),
        ({"notes": "n" * 2001}, InvalidInputError),
    ],
)
def test_invalid_answers(answers: dict[str, Any], error: type[DomainError]) -> None:
    with pytest.raises(error) as caught:
        an_entry(**answers).cleaned()
    assert caught.type is error


def test_texts_are_tidied() -> None:
    entry = an_entry(sleep_quality=7, has_soreness=True, soreness_areas=" Legs\n", notes="  ")

    cleaned = entry.cleaned()

    assert (cleaned.soreness_areas, cleaned.notes) == ("Legs", None)


def test_the_answers_never_reach_the_logs() -> None:
    assert not any(str(answer) in repr(an_entry()) for answer in ("Jambes", "Réveil", 440))


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, {}),
        ({"sleep_quality": 9}, {"sleep_quality": 9}),
        ({"sleep_quality": None, "notes": None}, {"sleep_quality": None, "notes": None}),
        ({"soreness_areas": None}, {"soreness_areas": None}),
        ({"soreness_areas": "Dos"}, {"soreness_areas": "Dos"}),
        # The areas follow the soreness.
        ({"has_soreness": False}, {"has_soreness": False, "soreness_areas": None}),
        ({"has_soreness": None}, {"has_soreness": None, "soreness_areas": None}),
    ],
)
def test_a_change_only_touches_what_is_given(
    changes: HealthAnswers, expected: dict[str, Any]
) -> None:
    entry, now = an_entry(), CREATED + timedelta(days=1)

    assert entry.edited(now, **changes) == replace(entry, **expected, updated_at=now)


def test_a_change_follows_the_same_rules() -> None:
    now = CREATED + timedelta(days=1)

    with pytest.raises(EmptyHealthEntryError):
        an_entry(sleep_quality=7).edited(now, sleep_quality=None)
    with pytest.raises(InvalidInputError):
        an_entry(sleep_quality=7).edited(now, soreness_areas="Legs")
    with pytest.raises(InvalidInputError):
        an_entry().edited(now, has_soreness=False, soreness_areas="Legs")


@pytest.mark.parametrize(
    ("today", "monday"),
    [
        (date(2027, 1, 11), date(2027, 1, 11)),
        (date(2027, 1, 15), date(2027, 1, 11)),
        (date(2027, 1, 17), date(2027, 1, 11)),
        (date(2027, 1, 18), date(2027, 1, 18)),
        # A week across two years.
        (date(2027, 1, 1), date(2026, 12, 28)),
    ],
)
def test_what_is_open(today: date, monday: date) -> None:
    assert open_periods(DAILY, today) == (DAY, [today - timedelta(days=n) for n in range(7)])
    assert open_periods(WEEKLY, today) == (WEEK, [monday, monday - timedelta(days=7)])


@pytest.mark.parametrize(
    ("frequency", "period", "starts_on", "is_open"),
    [
        (DAILY, DAY, TODAY, True),
        (DAILY, DAY, TODAY - timedelta(days=6), True),
        (DAILY, DAY, TODAY - timedelta(days=7), False),
        (DAILY, DAY, TODAY + timedelta(days=1), False),
        (WEEKLY, WEEK, MONDAY, True),
        (WEEKLY, WEEK, MONDAY - timedelta(days=7), True),
        (WEEKLY, WEEK, MONDAY - timedelta(days=14), False),
        (WEEKLY, WEEK, MONDAY + timedelta(days=7), False),
        # Only a Monday names a week.
        (WEEKLY, WEEK, TODAY, False),
        # The frequency decides, even when the day is open for both.
        (DAILY, WEEK, MONDAY, False),
        (WEEKLY, DAY, MONDAY, False),
    ],
)
async def test_filling_in_an_entry(
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    health: HealthEntryService,
    frequency: HealthFrequency,
    period: HealthPeriod,
    starts_on: date,
    is_open: bool,
) -> None:
    set_up(work, ALICE, health_frequency=frequency)

    # `ALICE` still has her former frequency: the one that is saved decides.
    if not is_open:
        with pytest.raises(HealthPeriodClosedError):
            await health.create(ALICE, period=period, starts_on=starts_on, **COMPLETE)
        assert not work.saved_health_entries
        return
    entry = await health.create(ALICE, period=period, starts_on=starts_on, **COMPLETE)

    expected = replace(
        an_entry(period=period, starts_on=starts_on),
        id=entry.id,
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert entry == expected
    assert work.saved_health_entries == {entry.id: entry}


async def test_the_day_changes_at_midnight_in_paris(
    clock: FakeClock, health: HealthEntryService
) -> None:
    tomorrow = TODAY + timedelta(days=1)
    # 23:59 in Paris, one hour more than in UTC.
    clock.advance(datetime(2027, 1, 15, 22, 59, tzinfo=UTC) - clock.now())
    with pytest.raises(HealthPeriodClosedError):
        await health.create(ALICE, period=DAY, starts_on=tomorrow, **COMPLETE)
    assert (await health.to_fill_in(ALICE))[1][0] == OpenPeriod(TODAY, None)

    clock.advance(timedelta(minutes=1))

    assert (await health.to_fill_in(ALICE))[1][0] == OpenPeriod(tomorrow, None)
    await health.create(ALICE, period=DAY, starts_on=tomorrow, **COMPLETE)
    # The form opened before midnight can still be saved after it.
    await health.create(ALICE, period=DAY, starts_on=TODAY, **COMPLETE)


async def test_one_entry_for_each_period(
    work: InMemoryUnitOfWork, health: HealthEntryService
) -> None:
    first = await health.create(ALICE, period=DAY, starts_on=MONDAY, sleep_quality=7)

    with pytest.raises(HealthEntryExistsError):
        await health.create(ALICE, period=DAY, starts_on=MONDAY, sleep_quality=1)
    assert work.saved_health_entries == {first.id: first}

    # Someone else, then the week that starts on the same day.
    await health.create(BOB, period=DAY, starts_on=MONDAY, sleep_quality=7)
    set_up(work, ALICE, health_frequency=WEEKLY)
    await health.create(ALICE, period=WEEK, starts_on=MONDAY, sleep_quality=7)
    assert len(work.saved_health_entries) == 3


async def test_what_is_left_to_fill_in(
    work: InMemoryUnitOfWork, health: HealthEntryService
) -> None:
    today, oldest = an_entry(), an_entry(starts_on=TODAY - timedelta(days=6))
    this_week = an_entry(period=WEEK, starts_on=MONDAY)
    save(work, today, oldest, this_week)
    # Neither too old, nor of someone else.
    save(work, an_entry(starts_on=TODAY - timedelta(days=7)), an_entry(BOB, starts_on=MONDAY))
    yesterday = TODAY - timedelta(days=1)

    period, days = await health.to_fill_in(ALICE)
    assert period is DAY
    assert (len(days), days[0], days[1], days[6]) == (
        7,
        OpenPeriod(TODAY, today),
        OpenPeriod(yesterday, None),
        OpenPeriod(oldest.starts_on, oldest),
    )
    assert [each.entry for each in days[1:6]] == [None] * 5

    weekly = set_up(work, ALICE, health_frequency=WEEKLY)
    assert await health.to_fill_in(weekly) == (
        WEEK,
        [OpenPeriod(MONDAY, this_week), OpenPeriod(MONDAY - timedelta(days=7), None)],
    )


async def test_changing_the_frequency_keeps_the_former_entries(
    work: InMemoryUnitOfWork, health: HealthEntryService
) -> None:
    monday, wednesday = an_entry(starts_on=MONDAY), an_entry(starts_on=date(2027, 1, 13))
    save(work, monday, wednesday)
    set_up(work, ALICE, health_frequency=WEEKLY)

    week = await health.create(ALICE, period=WEEK, starts_on=MONDAY, sleep_quality=7)

    assert await health.of_user(ALICE, ALICE.id, 20, 0) == Page([wednesday, week, monday], 3)
    # And they can still be corrected.
    corrected = await health.update(ALICE, monday.id, sleep_quality=2)
    assert corrected.sleep_quality == 2


async def test_an_old_entry_can_be_corrected_and_deleted(
    work: InMemoryUnitOfWork, health: HealthEntryService
) -> None:
    old = an_entry(starts_on=date(2020, 2, 29))
    save(work, old)

    await health.update(ALICE, old.id, notes="Better than I thought")
    assert work.saved_health_entries[old.id].notes == "Better than I thought"

    await health.delete(ALICE, old.id)
    assert not work.saved_health_entries


@pytest.mark.parametrize("viewer", [BOB, ADMIN], ids=["member", "admin"])
async def test_what_the_others_can_do(
    work: InMemoryUnitOfWork, health: HealthEntryService, viewer: User
) -> None:
    """The same for an admin as for anyone: the maintainer decided it."""
    entry = an_entry()
    save(work, entry)

    assert await health.of_user(viewer, ALICE.id, 20, 0) == Page([entry], 1)
    assert await health.get(viewer, entry.id) == entry
    with pytest.raises(ForbiddenError):
        await health.update(viewer, entry.id, notes="Changed")
    with pytest.raises(ForbiddenError):
        await health.delete(viewer, entry.id)

    set_up(work, ALICE, health_shared=False)

    with pytest.raises(HealthPrivateError):
        await health.of_user(viewer, ALICE.id, 20, 0)
    # Every attempt says the same thing as for an entry that does not exist.
    for entry_id in (entry.id, uuid4()):
        with pytest.raises(NotFoundError, match="Health entry not found"):
            await health.get(viewer, entry_id)
        with pytest.raises(NotFoundError, match="Health entry not found"):
            await health.update(viewer, entry_id, notes="Changed")
        with pytest.raises(NotFoundError, match="Health entry not found"):
            await health.delete(viewer, entry_id)
    assert work.saved_health_entries == {entry.id: entry}

    set_up(work, ALICE, health_shared=True)
    assert await health.of_user(viewer, ALICE.id, 20, 0) == Page([entry], 1)


async def test_a_private_history_stays_open_to_its_owner(
    work: InMemoryUnitOfWork, health: HealthEntryService
) -> None:
    old = an_entry(starts_on=date(2020, 2, 29))
    save(work, old)
    set_up(work, ALICE, health_shared=False)

    new = await health.create(ALICE, period=DAY, starts_on=TODAY, sleep_quality=7)

    assert await health.of_user(ALICE, ALICE.id, 20, 0) == Page([new, old], 2)
    assert await health.get(ALICE, old.id) == old
    await health.update(ALICE, old.id, notes=None)
    await health.delete(ALICE, old.id)
    assert await health.of_user(ALICE, ALICE.id, 20, 0) == Page([new], 1)


async def test_the_pages(work: InMemoryUnitOfWork, health: HealthEntryService) -> None:
    entries = [an_entry(starts_on=TODAY - timedelta(days=n)) for n in range(5)]
    save(work, *reversed(entries))

    assert await health.of_user(BOB, ALICE.id, 2, 0) == Page(entries[:2], 5)
    assert await health.of_user(BOB, ALICE.id, 2, 4) == Page(entries[4:], 5)
    assert await health.of_user(BOB, ALICE.id, 2, 6) == Page([], 5)


async def test_someone_without_an_account_any_more(
    work: InMemoryUnitOfWork, health: HealthEntryService
) -> None:
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError, match="User not found"):
        await health.of_user(BOB, ALICE.id, 20, 0)
    with pytest.raises(NotFoundError, match="User not found"):
        await health.create(ALICE, period=DAY, starts_on=TODAY, **COMPLETE)
    assert not work.saved_health_entries
