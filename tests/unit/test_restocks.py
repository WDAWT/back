"""Rules on restocks: what is accepted, who sees them, and what they prevent."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.domain.exceptions import (
    DoseUnitInUseError,
    ForbiddenError,
    FuturePurchaseError,
    InvalidQuantityError,
    NotFoundError,
)
from src.domain.model.restock import Restock
from src.domain.model.stock import Stock
from src.domain.model.supplement import DoseUnit, Supplement
from src.domain.model.user import User
from src.domain.services.images import ImageService
from src.domain.services.restocks import RestockService
from src.domain.services.supplements import SupplementService
from tests.fakes.clock import FakeClock
from tests.fakes.images import FakeDefaultImages, FakeImageConverter, InMemoryImageStorage
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB

DAY = timedelta(days=1)


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def supplements(work: InMemoryUnitOfWork, clock: FakeClock) -> SupplementService:
    images = ImageService(InMemoryImageStorage(), FakeImageConverter(), FakeDefaultImages())
    return SupplementService(lambda: work, images, clock)


@pytest.fixture
def restocks(work: InMemoryUnitOfWork, clock: FakeClock) -> RestockService:
    return RestockService(lambda: work, clock)


@pytest.fixture
async def magnesium(supplements: SupplementService) -> Supplement:
    return await add(supplements)


async def add(supplements: SupplementService, owner: User = ALICE) -> Supplement:
    """Four capsules a day."""
    return await supplements.create(
        owner,
        name="Magnesium",
        dose_amount=Decimal(2),
        dose_unit=DoseUnit.CAPSULE,
        intakes_per_day=2,
    )


async def buy(
    restocks: RestockService, supplement: Supplement, on: date, quantity: str = "120"
) -> Restock:
    return await restocks.create(ALICE, supplement.id, purchased_on=on, quantity=Decimal(quantity))


async def test_a_restock_gives_a_stock_and_deleting_it_takes_it_back(
    restocks: RestockService, magnesium: Supplement, clock: FakeClock
) -> None:
    today = clock.today()
    assert await restocks.program(ALICE) == [(magnesium, None)]

    first = await buy(restocks, magnesium, today - 10 * DAY)
    assert await restocks.program(ALICE) == [(magnesium, Stock(Decimal(80), today + 20 * DAY))]

    second = await buy(restocks, magnesium, today)
    assert await restocks.program(ALICE) == [(magnesium, Stock(Decimal(200), today + 50 * DAY))]

    clock.advance(DAY)
    assert await restocks.program(ALICE) == [(magnesium, Stock(Decimal(196), today + 50 * DAY))]

    await restocks.delete(ALICE, second.id)
    assert await restocks.program(ALICE) == [(magnesium, Stock(Decimal(76), today + 20 * DAY))]

    await restocks.delete(ALICE, first.id)
    assert await restocks.program(ALICE) == [(magnesium, None)]


async def test_each_supplement_has_its_own_stock(
    restocks: RestockService,
    supplements: SupplementService,
    magnesium: Supplement,
    clock: FakeClock,
) -> None:
    zinc, creatine = await add(supplements), await add(supplements)
    await add(supplements, BOB)
    await buy(restocks, magnesium, clock.today(), "40")
    await buy(restocks, creatine, clock.today(), "80")

    program = await restocks.program(ALICE)

    assert program == [
        (magnesium, Stock(Decimal(40), clock.today() + 10 * DAY)),
        (zinc, None),
        (creatine, Stock(Decimal(80), clock.today() + 20 * DAY)),
    ]
    assert await restocks.program(ADMIN) == []
    [only] = await restocks.history(ALICE, creatine.id)
    assert only.quantity == 80


async def test_a_restock_keeps_what_was_entered(
    restocks: RestockService, magnesium: Supplement, clock: FakeClock
) -> None:
    restock = await buy(restocks, magnesium, clock.today() - DAY, "0.5")

    assert restock == Restock(
        id=restock.id,
        supplement_id=magnesium.id,
        purchased_on=clock.today() - DAY,
        quantity=Decimal("0.5"),
        created_at=clock.now(),
        reminded_at=None,
    )
    assert await restocks.history(ALICE, magnesium.id) == [restock]


async def test_the_history_goes_from_the_latest_purchase_to_the_oldest(
    restocks: RestockService, magnesium: Supplement, clock: FakeClock
) -> None:
    entered = {}
    for days_ago in (5, 20, 0, 5):
        clock.advance(timedelta(minutes=1))
        entered[clock.now()] = await buy(restocks, magnesium, clock.today() - days_ago * DAY)
    first, oldest, latest, same_day = entered.values()

    history = await restocks.history(ALICE, magnesium.id)

    assert history == [latest, same_day, first, oldest]


@pytest.mark.parametrize(
    ("now", "accepted"),
    [
        (datetime(2027, 1, 15, 22, 59, tzinfo=UTC), date(2027, 1, 15)),
        # Already the next day in France.
        (datetime(2027, 1, 15, 23, 0, tzinfo=UTC), date(2027, 1, 16)),
    ],
)
async def test_nothing_is_bought_in_the_future(
    restocks: RestockService,
    magnesium: Supplement,
    clock: FakeClock,
    now: datetime,
    accepted: date,
) -> None:
    clock.advance(now - clock.now())

    with pytest.raises(FuturePurchaseError):
        await buy(restocks, magnesium, accepted + DAY)
    restock = await buy(restocks, magnesium, accepted)

    assert await restocks.history(ALICE, magnesium.id) == [restock]


@pytest.mark.parametrize("quantity", ["0", "-1", "0.0001", "1.0005", "10000000", "1e999999"])
async def test_refused_quantities(
    restocks: RestockService, magnesium: Supplement, clock: FakeClock, quantity: str
) -> None:
    with pytest.raises(InvalidQuantityError, match=r"more than 0 and at most 9999999\.999"):
        await buy(restocks, magnesium, clock.today(), quantity)

    assert await restocks.history(ALICE, magnesium.id) == []


@pytest.mark.parametrize("quantity", ["0.001", "2.5000", "9999999.999"])
async def test_accepted_quantities(
    restocks: RestockService, magnesium: Supplement, clock: FakeClock, quantity: str
) -> None:
    restock = await buy(restocks, magnesium, clock.today(), quantity)

    assert restock.quantity == Decimal(quantity)


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_only_the_owner_sees_and_changes_the_restocks(
    restocks: RestockService,
    work: InMemoryUnitOfWork,
    magnesium: Supplement,
    clock: FakeClock,
    stranger: User,
) -> None:
    restock = await buy(restocks, magnesium, clock.today())

    for attempt in (
        restocks.history(stranger, magnesium.id),
        restocks.create(stranger, magnesium.id, purchased_on=clock.today(), quantity=Decimal(1)),
        restocks.delete(stranger, restock.id),
    ):
        with pytest.raises(ForbiddenError):
            await attempt

    assert work.saved_restocks == {restock.id: restock}
    assert await restocks.program(stranger) == []


async def test_the_unit_cannot_change_while_restocks_are_counted_in_it(
    restocks: RestockService,
    supplements: SupplementService,
    magnesium: Supplement,
    clock: FakeClock,
) -> None:
    restock = await buy(restocks, magnesium, clock.today())

    with pytest.raises(DoseUnitInUseError):
        await supplements.update(
            ALICE, magnesium.id, dose_unit=DoseUnit.TABLET, name="Magnesium tablets"
        )
    assert await supplements.get(magnesium.id) == magnesium

    # The same unit is not a change, and the rest can still be edited.
    edited = await supplements.update(
        ALICE, magnesium.id, dose_unit=DoseUnit.CAPSULE, dose_amount=Decimal(1)
    )
    assert edited.dose.amount == 1

    await restocks.delete(ALICE, restock.id)
    edited = await supplements.update(ALICE, magnesium.id, dose_unit=DoseUnit.TABLET)
    assert edited.dose_unit == DoseUnit.TABLET


async def test_what_does_not_exist_or_not_any_more(
    restocks: RestockService,
    supplements: SupplementService,
    magnesium: Supplement,
    clock: FakeClock,
) -> None:
    restock = await buy(restocks, magnesium, clock.today())
    await supplements.delete(ALICE, magnesium.id)

    for missing in (restock.id, uuid4()):
        with pytest.raises(NotFoundError, match="Restock not found"):
            await restocks.delete(ALICE, missing)
    for missing in (magnesium.id, uuid4()):
        with pytest.raises(NotFoundError, match="Supplement not found"):
            await restocks.history(ALICE, missing)
        with pytest.raises(NotFoundError, match="Supplement not found"):
            await restocks.create(ALICE, missing, purchased_on=clock.today(), quantity=Decimal(1))
