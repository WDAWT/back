"""The restock e-mails: who receives one, when, and what becomes of the calendar."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.adapters.security.token_provider import JwtTokenProvider
from src.domain.exceptions import (
    EmailNotVerifiedError,
    InvalidThresholdError,
    NotFoundError,
)
from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus
from src.domain.model.restock_email import RestockEmailSettings
from src.domain.model.supplement import Supplement
from src.domain.model.user import User
from src.domain.services.images import ImageService
from src.domain.services.restock_calendars import RestockCalendarService
from src.domain.services.restock_emails import RestockEmailService
from src.domain.services.restocks import RestockService
from src.domain.services.supplements import SupplementService
from tests.fakes.clock import FakeClock
from tests.fakes.images import FakeDefaultImages, FakeImageConverter, InMemoryImageStorage
from tests.fakes.mailer import FakeMailer
from tests.fakes.unit_of_work import InMemoryUnitOfWork, InMemoryUserRepository
from tests.unit.helpers import ALICE, BOB, CREATED, add, buy

DAY = timedelta(days=1)
SITE = "https://front.example"


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    for user in (ALICE, BOB):
        work.saved_users[user.id] = replace(user, email_verified_at=CREATED)
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
def emails(work: InMemoryUnitOfWork, clock: FakeClock, mailer: FakeMailer) -> RestockEmailService:
    # The address of the site ends with a slash in the settings.
    tokens = JwtTokenProvider("a secret" * 4)
    return RestockEmailService(lambda: work, tokens, mailer, clock, f"{SITE}/")


@pytest.fixture
def calendars(work: InMemoryUnitOfWork, clock: FakeClock) -> RestockCalendarService:
    return RestockCalendarService(lambda: work, clock)


@pytest.fixture
def add_ending(work: InMemoryUnitOfWork, clock: FakeClock) -> Callable[..., Supplement]:
    """Adds a supplement, bought in a quantity that lasts for this number of days from now."""

    def add_one(name: str, days: int, owner: User = ALICE) -> Supplement:
        supplement = add(work, name, owner)
        buy(work, clock, supplement, days=10 + days, ago=10)
        return supplement

    return add_one


def token_of(settings: RestockEmailSettings) -> str:
    assert settings.calendar is not None
    return settings.calendar.calendar.token


def names(mailer: FakeMailer) -> list[list[str]]:
    """What each e-mail lists."""
    return [[item.supplement.name for item in sent.event.items] for sent in mailer.restocks]


def event_day(settings: RestockEmailSettings) -> date | None:
    assert settings.calendar is not None
    return None if settings.calendar.event is None else settings.calendar.event.day


async def test_the_settings_before_anything(emails: RestockEmailService) -> None:
    assert await emails.settings(ALICE.id) == RestockEmailSettings(
        enabled=False,
        threshold_days=30,
        language=Language.FRENCH,
        next_email_count=0,
        calendar=None,
    )


async def test_the_settings_of_nobody(emails: RestockEmailService) -> None:
    with pytest.raises(NotFoundError):
        await emails.settings(uuid4())


async def test_the_e_mails_need_a_confirmed_address(
    work: InMemoryUnitOfWork, emails: RestockEmailService
) -> None:
    work.saved_users[ALICE.id] = ALICE

    with pytest.raises(EmailNotVerifiedError):
        await emails.update(ALICE.id, enabled=True)
    assert work.saved_users[ALICE.id] == ALICE
    assert not work.saved_restock_calendars

    # The other settings do not send anything.
    settings = await emails.update(ALICE.id, threshold_days=60, language=Language.ENGLISH)
    assert (settings.enabled, settings.threshold_days, settings.language) == (False, 60, "en")


async def test_only_what_is_given_changes(emails: RestockEmailService) -> None:
    await emails.update(ALICE.id, enabled=True, threshold_days=80, language=Language.ENGLISH)

    settings = await emails.update(ALICE.id)
    assert (settings.enabled, settings.threshold_days, settings.language) == (True, 80, "en")


async def test_a_wrong_threshold_changes_nothing(
    work: InMemoryUnitOfWork, emails: RestockEmailService
) -> None:
    before = work.saved_users[ALICE.id]

    with pytest.raises(InvalidThresholdError):
        await emails.update(ALICE.id, enabled=True, threshold_days=7)

    assert work.saved_users[ALICE.id] == before
    assert not work.saved_restock_calendars


async def test_everything_already_below_the_threshold_makes_one_e_mail(
    emails: RestockEmailService,
    mailer: FakeMailer,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    add_ending("Whey", 30)
    add_ending("Zinc", 31)
    add_ending("Iron", 5)

    settings = await emails.update(ALICE.id, enabled=True)
    assert settings.next_email_count == 2
    # The e-mail says it first.
    assert event_day(settings) is None

    assert await emails.run() == 1

    [sent] = mailer.restocks
    assert names(mailer) == [["Iron", "Whey"]]
    assert [item.days_left for item in sent.event.items] == [5, 30]
    assert [item.supplement.name for item in sent.new] == ["Iron", "Whey"]
    assert (sent.to, sent.username, sent.language) == (ALICE.email, "Alice", Language.FRENCH)
    assert (sent.threshold_days, sent.calendar_status) == (30, CalendarStatus.NOT_ADDED)
    assert sent.calendar_url == f"{SITE}/calendar#token={token_of(settings)}"
    assert (sent.program_url, sent.settings_url) == (f"{SITE}/me", f"{SITE}/settings#reminders")
    # It must never end up in the logs.
    assert ALICE.email not in repr(sent)
    assert token_of(settings) not in repr(sent)

    settings = await emails.settings(ALICE.id)
    assert settings.next_email_count == 0
    # What the e-mail announces is what the calendar shows.
    assert event_day(settings) == sent.event.day == clock.today() + DAY


async def test_the_life_of_a_program(
    work: InMemoryUnitOfWork, emails: RestockEmailService, mailer: FakeMailer, clock: FakeClock
) -> None:
    """The example of docs/database.md, day after day."""
    clock.advance(date(2026, 12, 23) - clock.today())
    program = {}
    for name, days in {
        "Omega-3": -2,
        "Vitamin D3": 6,
        "Magnesium": 26,
        "Whey": 36,
        "Creatine": 62,
        "Zinc": 67,
    }.items():
        program[name] = add(work, name)
        buy(work, clock, program[name], days=50 + days, ago=50)
    await emails.update(ALICE.id, enabled=True)
    # After the hour of the job.
    clock.advance(DAY)

    purchases = {
        date(2026, 12, 26): {"Omega-3": 60, "Vitamin D3": 90},
        date(2027, 1, 10): {"Magnesium": 90},
        date(2027, 1, 20): {"Whey": 60},
    }
    sent: dict[date, list[str]] = {}
    events: dict[date, date | None] = {}
    while clock.today() < date(2027, 1, 25):
        if await emails.run():
            sent[clock.today()] = names(mailer)[-1]
        for name, days in purchases.get(clock.today(), {}).items():
            buy(work, clock, program[name], days=days)
        day = event_day(await emails.settings(ALICE.id))
        if [*events.values()][-1:] != [day]:
            events[clock.today()] = day
        clock.advance(DAY)

    assert sent == {
        date(2026, 12, 24): ["Omega-3", "Vitamin D3", "Magnesium"],
        date(2026, 12, 29): ["Magnesium", "Whey"],
        date(2027, 1, 24): ["Creatine"],
    }
    assert events == {
        date(2026, 12, 24): date(2026, 12, 25),
        date(2026, 12, 26): date(2027, 1, 11),
        date(2027, 1, 10): date(2027, 1, 21),
        date(2027, 1, 20): None,
        date(2027, 1, 24): date(2027, 2, 16),
    }


async def test_only_the_newcomer_is_new(
    emails: RestockEmailService,
    mailer: FakeMailer,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    add_ending("Iron", 20)
    add_ending("Whey", 31)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()
    clock.advance(DAY)

    assert await emails.run() == 1

    assert names(mailer) == [["Iron"], ["Iron", "Whey"]]
    assert [item.supplement.name for item in mailer.restocks[-1].new] == ["Whey"]


async def test_a_purchase_that_is_not_enough_only_moves_the_event(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    whey = add_ending("Whey", 12)
    await emails.update(ALICE.id, enabled=True)
    assert await emails.run() == 1
    assert event_day(await emails.settings(ALICE.id)) == clock.today() + 5 * DAY

    buy(work, clock, whey, days=10)
    clock.advance(DAY)

    assert await emails.run() == 0
    assert event_day(await emails.settings(ALICE.id)) == clock.today() + 14 * DAY


async def test_enough_purchases_deserve_another_e_mail_later(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    whey = add_ending("Whey", 12)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()
    buy(work, clock, whey, days=20)

    sent = []
    for day in range(1, 40):
        clock.advance(DAY)
        sent += [day] * await emails.run()

    # 32 days on the day of the purchase, so 30 two days later.
    assert sent == [2]


@pytest.mark.parametrize(("bought", "sent"), [(29, []), (30, [1]), (31, [2])])
async def test_a_purchase_above_the_threshold_for_a_day_only(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
    bought: int,
    sent: list[int],
) -> None:
    """The next morning is too late to see that it was above."""
    whey = add_ending("Whey", 1)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()

    restocks = RestockService(lambda: work, clock)
    await restocks.create(ALICE, whey.id, purchased_on=clock.today(), quantity=Decimal(bought))

    received = []
    for day in range(1, 32):
        clock.advance(DAY)
        received += [day] * await emails.run()
    assert received == sent


async def test_a_smaller_dose_above_the_threshold_for_a_day_only(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    whey = add_ending("Whey", 16)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()
    images = ImageService(InMemoryImageStorage(), FakeImageConverter(), FakeDefaultImages())
    supplements = SupplementService(lambda: work, images, clock)

    # Another name changes nothing.
    await supplements.update(ALICE, whey.id, name="Protein")
    clock.advance(DAY)
    assert await emails.run() == 0

    # The 15 capsules that are left now last 31 days, so 30 the next morning.
    await supplements.update(ALICE, whey.id, dose_amount=Decimal("0.48"))
    assert work.saved_supplements[whey.id].restock_emailed_at is None
    clock.advance(DAY)
    assert await emails.run() == 1


async def test_a_purchase_then_a_higher_threshold_on_the_same_day(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    whey = add_ending("Whey", 5)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()
    restocks = RestockService(lambda: work, clock)
    await restocks.create(ALICE, whey.id, purchased_on=clock.today(), quantity=Decimal(60))

    settings = await emails.update(ALICE.id, threshold_days=80)

    # Bought since the e-mail, and to buy again according to the new threshold.
    assert (settings.next_email_count, event_day(settings)) == (1, None)
    clock.advance(DAY)
    assert await emails.run() == 1


async def test_a_threshold_that_goes_down_and_up_again_says_nothing_twice(
    emails: RestockEmailService, add_ending: Callable[..., Supplement]
) -> None:
    add_ending("Whey", 20)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()

    await emails.update(ALICE.id, threshold_days=8)
    settings = await emails.update(ALICE.id, threshold_days=30)

    assert settings.next_email_count == 0
    assert await emails.run() == 0


async def test_a_higher_threshold_is_told_the_next_morning(
    emails: RestockEmailService, mailer: FakeMailer, add_ending: Callable[..., Supplement]
) -> None:
    for name, days in {"Iron": 20, "Whey": 50, "Zinc": 60}.items():
        add_ending(name, days)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()

    assert (await emails.update(ALICE.id, threshold_days=60)).next_email_count == 3
    assert await emails.run() == 1

    assert names(mailer) == [["Iron"], ["Iron", "Whey", "Zinc"]]
    assert [item.supplement.name for item in mailer.restocks[-1].new] == ["Whey", "Zinc"]


async def test_a_lower_threshold_empties_the_list(
    work: InMemoryUnitOfWork, emails: RestockEmailService, add_ending: Callable[..., Supplement]
) -> None:
    whey = add_ending("Whey", 20)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()

    settings = await emails.update(ALICE.id, threshold_days=10)
    assert event_day(settings) is None
    assert await emails.run() == 0

    # Above the threshold once more, so it will be said again.
    assert work.saved_supplements[whey.id].restock_emailed_at is None


async def test_what_ran_out_long_ago_is_forgotten_until_it_is_bought(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    whey = add_ending("Whey", 0)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()

    clock.advance(30 * DAY)
    assert event_day(await emails.settings(ALICE.id)) is not None
    clock.advance(DAY)
    assert event_day(await emails.settings(ALICE.id)) is None
    assert await emails.run() == 0

    buy(work, clock, whey, days=35)
    sent = []
    for day in range(10):
        sent += [day] * await emails.run()
        clock.advance(DAY)
    assert sent == [5]


async def test_turning_the_e_mails_off_empties_the_calendar_and_keeps_its_address(
    emails: RestockEmailService,
    calendars: RestockCalendarService,
    mailer: FakeMailer,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    add_ending("Whey", 12)
    token = token_of(await emails.update(ALICE.id, enabled=True))
    await emails.run()

    settings = await emails.update(ALICE.id, enabled=False)
    assert token_of(settings) == token
    assert (event_day(settings), settings.next_email_count) == (None, 0)
    assert (await calendars.view(token)).event is None
    clock.advance(DAY)
    assert await emails.run() == 0

    # As the first time: a single e-mail says everything.
    settings = await emails.update(ALICE.id, enabled=True)
    assert token_of(settings) == token
    assert settings.next_email_count == 1
    assert await emails.run() == 1
    assert names(mailer) == [["Whey"], ["Whey"]]


async def test_turning_on_what_is_already_on_says_nothing_again(
    emails: RestockEmailService, add_ending: Callable[..., Supplement]
) -> None:
    add_ending("Whey", 12)
    await emails.update(ALICE.id, enabled=True)
    await emails.run()

    assert (await emails.update(ALICE.id, enabled=True)).next_email_count == 0
    assert await emails.run() == 0


async def test_everyone_receives_their_own_list(
    emails: RestockEmailService, mailer: FakeMailer, add_ending: Callable[..., Supplement]
) -> None:
    add_ending("Whey", 12)
    add_ending("Zinc", 50, BOB)
    await emails.update(ALICE.id, enabled=True)
    await emails.update(BOB.id, enabled=True, threshold_days=60, language=Language.ENGLISH)

    assert await emails.run() == 2

    assert names(mailer) == [["Whey"], ["Zinc"]]
    assert [sent.to for sent in mailer.restocks] == [ALICE.email, BOB.email]
    assert [sent.language for sent in mailer.restocks] == ["fr", "en"]


async def test_an_e_mail_that_does_not_leave_is_sent_the_next_morning(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    mailer: FakeMailer,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
    caplog: pytest.LogCaptureFixture,
) -> None:
    said = add_ending("Iron", 20)
    add_ending("Whey", 31)
    token = token_of(await emails.update(ALICE.id, enabled=True))
    await emails.run()
    said_at = clock.now()
    clock.advance(DAY)

    mailer.is_down = True
    assert await emails.run() == 0
    assert (await emails.settings(ALICE.id)).next_email_count == 2
    # What a former e-mail said stays in the calendar.
    assert work.saved_supplements[said.id].restock_emailed_at == said_at
    [problem] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert problem.getMessage() == "Could not send a restock e-mail: TimeoutError: timed out"
    assert token not in caplog.text

    mailer.is_down = False
    clock.advance(DAY)
    assert await emails.run() == 1
    assert [item.supplement.name for item in mailer.restocks[-1].new] == ["Whey"]


async def test_the_limit_of_the_day_leaves_the_e_mail_for_the_next_morning(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
    caplog: pytest.LogCaptureFixture,
) -> None:
    add_ending("Whey", 12)
    add_ending("Zinc", 12, BOB)
    for user in (ALICE, BOB):
        await emails.update(user.id, enabled=True)
    # The site has already sent 39 e-mails today, of any kind.
    work.saved_daily_emails[clock.today()] = 39

    assert await emails.run() == 1
    assert (await emails.settings(BOB.id)).next_email_count == 1
    assert work.saved_daily_emails[clock.today()] == 40
    assert not [record for record in caplog.records if record.levelname == "ERROR"]

    clock.advance(DAY)
    assert await emails.run() == 1
    assert (await emails.settings(BOB.id)).next_email_count == 0


async def test_the_day_of_the_limit_is_the_one_in_france(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    add_ending("Whey", 12)
    await emails.update(ALICE.id, enabled=True)
    # In France, the next day has already started.
    clock.advance(timedelta(hours=11, minutes=30))
    assert clock.today() == clock.now().date() + DAY
    work.saved_daily_emails[clock.now().date()] = 100

    assert await emails.run() == 1
    assert work.saved_daily_emails[clock.today()] == 1


async def test_a_problem_with_one_user_does_not_stop_the_others(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    mailer: FakeMailer,
    add_ending: Callable[..., Supplement],
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken = add_ending("Whey", 12)
    add_ending("Zinc", 12, BOB)
    for user in (ALICE, BOB):
        await emails.update(user.id, enabled=True)
    work.saved_supplements[broken.id] = replace(broken, doses=())

    assert await emails.run() == 1

    assert names(mailer) == [["Zinc"]]
    [problem] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert str(ALICE.id) in problem.getMessage()


async def test_the_list_of_users_can_be_out_of_date(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    add_ending: Callable[..., Supplement],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    add_ending("Whey", 12)
    await emails.update(BOB.id, enabled=True)

    async def read_before(_: InMemoryUserRepository) -> list[object]:
        # Deleted since then, and turned off since then.
        return [uuid4(), ALICE.id, BOB.id]

    monkeypatch.setattr(InMemoryUserRepository, "with_restock_emails", read_before)

    assert await emails.run() == 0
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


async def test_a_calendar_notes_its_reads_once_an_hour(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    calendars: RestockCalendarService,
    clock: FakeClock,
) -> None:
    token = token_of(await emails.update(ALICE.id, enabled=True))
    first = clock.now()

    # Reading the page of the calendar is not reading its address.
    await calendars.view(token)
    assert work.saved_restock_calendars[ALICE.id].read_at is None

    await calendars.read(token)
    clock.advance(timedelta(minutes=59))
    await calendars.read(token)
    assert work.saved_restock_calendars[ALICE.id].read_at == first

    clock.advance(timedelta(minutes=1))
    await calendars.read(token)
    assert work.saved_restock_calendars[ALICE.id].read_at == clock.now()

    settings = await emails.settings(ALICE.id)
    assert settings.calendar is not None
    assert settings.calendar.status is CalendarStatus.CONNECTED


async def test_a_calendar_and_a_file_do_not_forget_each_other(
    emails: RestockEmailService,
    calendars: RestockCalendarService,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    add_ending("Whey", 20)
    token = token_of(await emails.update(ALICE.id, enabled=True))
    await emails.run()

    await calendars.read(token)
    _, event = await calendars.download(token)
    calendar = (await calendars.view(token)).calendar
    assert (calendar.read_at, calendar.file_date) == (clock.now(), event.day)

    clock.advance(timedelta(hours=1))
    await calendars.read(token)
    calendar = (await calendars.view(token)).calendar
    assert (calendar.read_at, calendar.file_date) == (clock.now(), event.day)


async def test_the_file_is_right_until_the_date_changes(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    calendars: RestockCalendarService,
    mailer: FakeMailer,
    clock: FakeClock,
    add_ending: Callable[..., Supplement],
) -> None:
    whey = add_ending("Whey", 20)
    add_ending("Zinc", 32)
    token = token_of(await emails.update(ALICE.id, enabled=True))
    with pytest.raises(NotFoundError):
        await calendars.download(token)

    await emails.run()
    view, event = await calendars.download(token)
    assert view.event == event
    assert event.day == clock.today() + 13 * DAY
    assert (await calendars.view(token)).status is CalendarStatus.FILE_ADDED

    buy(work, clock, whey, days=5)
    clock.advance(2 * DAY)
    await emails.run()
    assert mailer.restocks[-1].calendar_status is CalendarStatus.FILE_OUTDATED
    assert mailer.restocks[-1].file_date == event.day


async def test_a_new_address_replaces_the_former_one(
    emails: RestockEmailService, calendars: RestockCalendarService
) -> None:
    former = token_of(await emails.update(ALICE.id, enabled=True))
    await calendars.read(former)

    settings = await emails.change_address(ALICE.id)

    assert settings.calendar is not None
    assert token_of(settings) != former
    # The calendars that read the former one do not work any more.
    assert settings.calendar.status is CalendarStatus.NOT_ADDED
    for use in (calendars.view, calendars.read, calendars.download):
        with pytest.raises(NotFoundError):
            await use(former)


async def test_the_former_address_does_not_connect_the_new_one(
    work: InMemoryUnitOfWork,
    emails: RestockEmailService,
    calendars: RestockCalendarService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    former = token_of(await emails.update(ALICE.id, enabled=True))
    view = await calendars.view(former)
    await emails.change_address(ALICE.id)

    async def view_before_the_change(_: str) -> object:
        return view

    monkeypatch.setattr(calendars, "view", view_before_the_change)
    await calendars.read(former)

    assert work.saved_restock_calendars[ALICE.id].read_at is None


async def test_there_is_no_address_to_change_before_the_first_time(
    emails: RestockEmailService,
) -> None:
    with pytest.raises(NotFoundError):
        await emails.change_address(ALICE.id)
