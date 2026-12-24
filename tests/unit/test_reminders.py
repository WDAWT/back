"""The daily job: who is warned, when, and only once."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.domain.model.notification import Notification
from src.domain.model.restock import Restock
from src.domain.model.supplement import Supplement
from src.domain.model.user import User
from src.domain.services.notifications import NotificationService
from src.domain.services.reminders import ReminderService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemorySupplementRepository, InMemoryUnitOfWork
from tests.unit.helpers import ALICE, BOB, a_supplement

DAY = timedelta(days=1)


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    for user in (ALICE, BOB):
        turn_reminders(work, user, on=True)
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def reminders(work: InMemoryUnitOfWork, clock: FakeClock) -> ReminderService:
    return ReminderService(lambda: work, clock)


@pytest.fixture
def magnesium(work: InMemoryUnitOfWork) -> Supplement:
    return add(work, "Magnésium")


def turn_reminders(work: InMemoryUnitOfWork, user: User, *, on: bool) -> None:
    work.saved_users[user.id] = replace(user, restock_reminders_enabled=on)


def add(work: InMemoryUnitOfWork, name: str, owner: User = ALICE) -> Supplement:
    supplement = a_supplement(owner, name)
    work.saved_supplements[supplement.id] = supplement
    return supplement


def buy(
    work: InMemoryUnitOfWork, clock: FakeClock, supplement: Supplement, *, days: int, ago: int = 0
) -> Restock:
    """Enters now a purchase that covers this number of days."""
    restock = Restock(
        id=uuid4(),
        supplement_id=supplement.id,
        purchased_on=clock.today() - ago * DAY,
        quantity=Decimal(days),
        created_at=clock.now(),
    )
    work.saved_restocks[restock.id] = restock
    return restock


def titles(work: InMemoryUnitOfWork, user: User = ALICE) -> list[str]:
    return [each.title for each in work.saved_notifications.values() if each.user_id == user.id]


@pytest.mark.parametrize(
    ("days_left", "created"), [(9, 0), (8, 0), (7, 1), (5, 1), (1, 1), (0, 1), (-30, 1)]
)
async def test_the_reminder_is_due_from_one_week_before(
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    reminders: ReminderService,
    magnesium: Supplement,
    days_left: int,
    created: int,
) -> None:
    buy(work, clock, magnesium, days=100 + days_left, ago=100)

    # The previous days may have been missed: the server was down.
    assert await reminders.run() == created
    assert len(titles(work)) == created


async def test_each_restock_gets_one_reminder(
    work: InMemoryUnitOfWork, clock: FakeClock, reminders: ReminderService, magnesium: Supplement
) -> None:
    async def run_for(days: int) -> list[int]:
        """The numbers of the days when a reminder was created."""
        created = []
        for day in range(days):
            created += [day] * await reminders.run()
            clock.advance(DAY)
        return created

    first = buy(work, clock, magnesium, days=10)
    assert await run_for(8) == [3]
    # 2 days are left, so the new run-out date is in 32 days.
    second = buy(work, clock, magnesium, days=30)
    assert await run_for(60) == [25]

    reminded = [work.saved_restocks[each.id].reminded_at for each in (first, second)]
    assert reminded == [each.created_at for each in work.saved_notifications.values()]


async def test_what_the_reminder_says(
    work: InMemoryUnitOfWork, clock: FakeClock, reminders: ReminderService, magnesium: Supplement
) -> None:
    buy(work, clock, magnesium, days=7)

    await reminders.run()

    [reminder] = work.saved_notifications.values()
    assert reminder == Notification(
        id=reminder.id,
        user_id=ALICE.id,
        supplement_id=magnesium.id,
        title="Magnésium\N{NO-BREAK SPACE}: pense à en racheter",
        description=(
            "D'après tes achats et ta dose, la rupture de stock est estimée au 22 janvier 2027."
        ),
        created_at=clock.now(),
        read_at=None,
    )


@pytest.mark.parametrize(
    ("day", "text"),
    [
        (date(2027, 2, 1), "au 1er février 2027."),
        (date(2027, 8, 21), "au 21 août 2027."),
        (date(2027, 12, 31), "au 31 décembre 2027."),
    ],
)
async def test_the_date_is_in_french(
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    reminders: ReminderService,
    magnesium: Supplement,
    day: date,
    text: str,
) -> None:
    clock.advance(day - clock.today())
    buy(work, clock, magnesium, days=1, ago=1)

    await reminders.run()

    [reminder] = work.saved_notifications.values()
    assert reminder.description.endswith(text)


async def test_a_deleted_reminder_does_not_come_back(
    work: InMemoryUnitOfWork, clock: FakeClock, reminders: ReminderService, magnesium: Supplement
) -> None:
    buy(work, clock, magnesium, days=7)
    await reminders.run()
    [reminder] = work.saved_notifications

    await NotificationService(lambda: work, clock).delete(ALICE, reminder)
    clock.advance(DAY)

    assert await reminders.run() == 0
    assert titles(work) == []


async def test_nothing_happens_while_reminders_are_off(
    work: InMemoryUnitOfWork, clock: FakeClock, reminders: ReminderService, magnesium: Supplement
) -> None:
    restock = buy(work, clock, magnesium, days=7)
    turn_reminders(work, ALICE, on=False)

    assert await reminders.run() == 0
    assert titles(work) == []
    assert work.saved_restocks[restock.id] == restock

    turn_reminders(work, ALICE, on=True)
    assert await reminders.run() == 1


async def test_it_is_about_the_restock_entered_last(
    work: InMemoryUnitOfWork, clock: FakeClock, reminders: ReminderService, magnesium: Supplement
) -> None:
    latest = buy(work, clock, magnesium, days=2)
    await reminders.run()
    clock.advance(timedelta(hours=1))

    # It moves the run-out date, so the first reminder is not true any more.
    forgotten = buy(work, clock, magnesium, days=13, ago=10)
    assert await reminders.run() == 1

    assert work.saved_restocks[latest.id].reminded_at == clock.now() - timedelta(hours=1)
    assert work.saved_restocks[forgotten.id].reminded_at == clock.now()


async def test_everyone_is_warned_about_their_own_supplements(
    work: InMemoryUnitOfWork, clock: FakeClock, reminders: ReminderService
) -> None:
    for name, owner, days in [
        ("Zinc", ALICE, 3),
        ("Creatine", ALICE, 30),
        ("Iron", ALICE, 7),
        ("Whey", BOB, 5),
    ]:
        buy(work, clock, add(work, name, owner), days=days)
    add(work, "Never bought")

    assert await reminders.run() == 3

    assert [title.split()[0] for title in titles(work)] == ["Zinc", "Iron"]
    assert [title.split()[0] for title in titles(work, BOB)] == ["Whey"]


async def test_a_problem_with_one_supplement_does_not_stop_the_others(
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    reminders: ReminderService,
    magnesium: Supplement,
    caplog: pytest.LogCaptureFixture,
) -> None:
    buy(work, clock, magnesium, days=7)
    work.saved_supplements[magnesium.id] = replace(magnesium, doses=())
    buy(work, clock, add(work, "Zinc"), days=7)

    assert await reminders.run() == 1

    assert [title.split()[0] for title in titles(work)] == ["Zinc"]
    [problem] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert str(magnesium.id) in problem.message


async def test_a_supplement_deleted_in_the_meantime_is_not_a_problem(
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    reminders: ReminderService,
    magnesium: Supplement,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    zinc = add(work, "Zinc")
    buy(work, clock, zinc, days=7)
    del work.saved_supplements[magnesium.id]

    async def read_before_the_deletion(_: InMemorySupplementRepository) -> list[Supplement]:
        return [magnesium, zinc]

    monkeypatch.setattr(InMemorySupplementRepository, "with_reminders", read_before_the_deletion)

    assert await reminders.run() == 1
    assert not [record for record in caplog.records if record.levelname == "ERROR"]
