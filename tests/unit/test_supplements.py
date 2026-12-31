"""Rules on supplements: what is accepted, who can change it, and what becomes of the old doses."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from src.domain.exceptions import (
    DoseUnitInUseError,
    ForbiddenError,
    InvalidDoseError,
    InvalidInputError,
    InvalidNutritionError,
    InvalidPurchaseUrlError,
    NotFoundError,
)
from src.domain.model.image import ImageSlot, supplement_prefix
from src.domain.model.nutrition import Nutrition
from src.domain.model.supplement import (
    EVERY_DAY,
    Dose,
    DoseUnit,
    ImageSource,
    Supplement,
    SupplementChanges,
    Weekday,
    usual_weekdays,
)
from src.domain.model.user import User
from src.domain.services.images import ImageService
from src.domain.services.supplements import SupplementService
from tests.fakes.clock import FakeClock
from tests.fakes.images import FakeDefaultImages, FakeImageConverter, InMemoryImageStorage
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, RICE, a_meal

DAY = timedelta(days=1)
MONDAY, TUESDAY, WEDNESDAY, _, FRIDAY, _, SUNDAY = Weekday
WHEY = Nutrition(Decimal(113), carbs=Decimal("1.5"), protein=Decimal(24), fat=Decimal("1.2"))


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def storage() -> InMemoryImageStorage:
    return InMemoryImageStorage()


@pytest.fixture
def supplements(
    work: InMemoryUnitOfWork, storage: InMemoryImageStorage, clock: FakeClock
) -> SupplementService:
    return SupplementService(
        lambda: work, ImageService(storage, FakeImageConverter(), FakeDefaultImages()), clock
    )


async def add_magnesium(supplements: SupplementService, owner: User = ALICE) -> Supplement:
    return await supplements.create(
        owner,
        name="Magnesium",
        dose_amount=Decimal(2),
        dose_unit=DoseUnit.CAPSULE,
        intakes_per_day=2,
    )


async def test_only_the_name_and_the_dose_are_required(
    supplements: SupplementService, clock: FakeClock
) -> None:
    magnesium = await add_magnesium(supplements)

    assert magnesium == Supplement(
        id=magnesium.id,
        owner_id=ALICE.id,
        name="Magnesium",
        dose_unit=DoseUnit.CAPSULE,
        doses=(Dose(clock.today(), Decimal(2), intakes_per_day=2, weekdays=EVERY_DAY),),
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert await supplements.get(magnesium.id) == magnesium


async def test_texts_are_tidied_and_an_empty_one_counts_as_none(
    supplements: SupplementService,
) -> None:
    magnesium = await add_magnesium(supplements)

    edited = await supplements.update(
        ALICE, magnesium.id, name=" Creatine\n", description="One line.\nAnother. ", timing="  "
    )

    assert edited.name == "Creatine"
    assert edited.description == "One line.\nAnother."
    assert edited.timing is None


@pytest.mark.parametrize(
    ("field", "max_length"),
    [
        ("name", 100),
        ("description", 2000),
        ("affiliate_code", 100),
        ("strength", 100),
        ("timing", 200),
    ],
)
async def test_texts_have_a_maximum_length(
    supplements: SupplementService, field: str, max_length: int
) -> None:
    magnesium = await add_magnesium(supplements)
    longest: SupplementChanges = {field: "é" * max_length}  # type: ignore[misc]
    too_long: SupplementChanges = {field: "é" * (max_length + 1)}  # type: ignore[misc]

    edited = await supplements.update(ALICE, magnesium.id, **longest)

    assert getattr(edited, field) == "é" * max_length
    with pytest.raises(InvalidInputError, match=f"{field.replace('_', ' ')}.*{max_length}"):
        await supplements.update(ALICE, magnesium.id, **too_long)


@pytest.mark.parametrize("name", ["", "   "])
async def test_the_name_cannot_be_empty(supplements: SupplementService, name: str) -> None:
    magnesium = await add_magnesium(supplements)

    with pytest.raises(InvalidInputError, match="name cannot be empty"):
        await supplements.update(ALICE, magnesium.id, name=name)


@pytest.mark.parametrize("amount", ["0.001", "0.1", "2.5000", "9999999.999"])
async def test_accepted_doses(supplements: SupplementService, amount: str) -> None:
    magnesium = await add_magnesium(supplements)

    edited = await supplements.update(ALICE, magnesium.id, dose_amount=Decimal(amount))

    assert edited.dose.amount == Decimal(amount)


@pytest.mark.parametrize(
    "changes",
    [
        *({"dose_amount": Decimal(amount)} for amount in ("0", "-1", "0.0001", "2.0005")),
        *({"dose_amount": Decimal(amount)} for amount in ("10000000", "1e999999", "1e-999999")),
        *({"intakes_per_day": number} for number in (-1, 0, 101)),
        {"weekdays": ()},
    ],
    ids=str,
)
async def test_refused_doses(
    supplements: SupplementService, work: InMemoryUnitOfWork, changes: SupplementChanges
) -> None:
    magnesium = await add_magnesium(supplements)

    with pytest.raises(InvalidDoseError):
        await supplements.update(ALICE, magnesium.id, **changes)

    assert work.saved_supplements == {magnesium.id: magnesium}


@pytest.mark.parametrize(
    ("typed", "saved"),
    [
        ("http://example.com", "http://example.com"),
        (" https://example.com/a?b=c#d ", "https://example.com/a?b=c#d"),
        ("HTTPS://Example.com/Path", "https://Example.com/Path"),
        ("https://boutique.exämple:8080/é", "https://boutique.exämple:8080/é"),
        ("", None),
    ],
)
async def test_accepted_purchase_links(
    supplements: SupplementService, typed: str, saved: str | None
) -> None:
    magnesium = await add_magnesium(supplements)

    edited = await supplements.update(ALICE, magnesium.id, purchase_url=typed)

    assert edited.purchase_url == saved


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "JavaScript://example.com/%0Aalert(1)",
        "java\nscript:alert(1)",
        "\x01javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "ftp://example.com",
        "//example.com",
        "example.com",
        "https:example.com",
        "https://",
        "https:///path",
        "https://[",
        "https://exam ple.com",
        "https://example.com/\u202e",
        "https://example.com/a\tb",
    ],
)
async def test_refused_purchase_links(supplements: SupplementService, link: str) -> None:
    magnesium = await add_magnesium(supplements)

    with pytest.raises(InvalidPurchaseUrlError):
        await supplements.update(ALICE, magnesium.id, purchase_url=link)


async def test_a_purchase_link_has_a_maximum_length(supplements: SupplementService) -> None:
    magnesium = await add_magnesium(supplements)
    link = "https://example.com/".ljust(2048, "a")

    assert (await supplements.update(ALICE, magnesium.id, purchase_url=link)).purchase_url == link
    with pytest.raises(InvalidInputError, match="2048"):
        await supplements.update(ALICE, magnesium.id, purchase_url=link + "a")


async def test_editing_keeps_what_is_not_mentioned_and_clears_what_is_none(
    supplements: SupplementService, clock: FakeClock
) -> None:
    magnesium = await add_magnesium(supplements)
    complete = await supplements.update(
        ALICE,
        magnesium.id,
        description="Bisglycinate",
        purchase_url="https://example.com",
        affiliate_code="ALICE10",
        strength="400 mg per capsule",
        timing="in the evening",
    )
    clock.advance(timedelta(minutes=1))

    edited = await supplements.update(ALICE, magnesium.id, description=None, timing="at noon")

    assert edited == replace(
        complete,
        description=None,
        timing="at noon",
        updated_at=complete.updated_at + timedelta(minutes=1),
    )
    assert await supplements.get(magnesium.id) == edited


async def test_a_new_dose_starts_today_and_keeps_the_previous_one(
    supplements: SupplementService, clock: FakeClock
) -> None:
    magnesium = await add_magnesium(supplements)
    clock.advance(10 * DAY)

    edited = await supplements.update(ALICE, magnesium.id, weekdays=(MONDAY, FRIDAY))

    today = clock.today()
    assert edited.doses == (
        Dose(today - 10 * DAY, Decimal(2), intakes_per_day=2, weekdays=EVERY_DAY),
        Dose(today, Decimal(2), intakes_per_day=2, weekdays=(MONDAY, FRIDAY)),
    )
    assert edited.dose == edited.doses[-1]


async def test_the_days_are_put_in_order_each_one_once(
    supplements: SupplementService, clock: FakeClock
) -> None:
    magnesium = await add_magnesium(supplements)
    chosen = await supplements.create(
        ALICE,
        name="Iron",
        dose_amount=Decimal(1),
        dose_unit=DoseUnit.TABLET,
        intakes_per_day=1,
        weekdays=(SUNDAY, FRIDAY, MONDAY, FRIDAY),
    )
    clock.advance(DAY)

    same = await supplements.update(ALICE, chosen.id, weekdays=(FRIDAY, MONDAY, SUNDAY, MONDAY))
    others = await supplements.update(ALICE, chosen.id, weekdays=(FRIDAY, MONDAY, TUESDAY))

    assert magnesium.dose.weekdays == EVERY_DAY == tuple(Weekday)
    assert chosen.dose.weekdays == (MONDAY, FRIDAY, SUNDAY)
    # The same days are not a new dose. As many other days are.
    assert same.doses == chosen.doses
    assert [dose.weekdays for dose in others.doses] == [
        (MONDAY, FRIDAY, SUNDAY),
        (MONDAY, TUESDAY, FRIDAY),
    ]


def test_the_days_of_a_dose_that_only_says_how_many_they_are() -> None:
    assert usual_weekdays(1) == (MONDAY,)
    assert usual_weekdays(3) == (MONDAY, TUESDAY, WEDNESDAY)
    assert usual_weekdays(7) == EVERY_DAY
    for number in (-1, 0, 8):
        with pytest.raises(InvalidDoseError):
            usual_weekdays(number)


async def test_changing_the_dose_again_on_the_same_day_replaces_it(
    supplements: SupplementService, clock: FakeClock
) -> None:
    magnesium = await add_magnesium(supplements)

    corrected = await supplements.update(ALICE, magnesium.id, dose_amount=Decimal(1))
    clock.advance(DAY)
    await supplements.update(ALICE, magnesium.id, dose_amount=Decimal(3))
    edited = await supplements.update(ALICE, magnesium.id, dose_amount=Decimal(4))

    assert [dose.amount for dose in corrected.doses] == [1]
    assert [dose.amount for dose in edited.doses] == [1, 4]


async def test_editing_something_else_does_not_touch_the_doses(
    supplements: SupplementService, clock: FakeClock
) -> None:
    magnesium = await add_magnesium(supplements)
    clock.advance(DAY)

    edited = await supplements.update(ALICE, magnesium.id, name="Zinc", dose_amount=Decimal("2.0"))

    assert edited.doses == magnesium.doses


async def test_changing_the_unit_erases_the_previous_doses(
    supplements: SupplementService, clock: FakeClock
) -> None:
    magnesium = await add_magnesium(supplements)
    clock.advance(DAY)
    await supplements.update(ALICE, magnesium.id, dose_amount=Decimal(3))
    clock.advance(DAY)

    edited = await supplements.update(ALICE, magnesium.id, dose_unit=DoseUnit.GRAM)

    assert edited.dose_unit == DoseUnit.GRAM
    assert edited.doses == (Dose(clock.today(), Decimal(3), intakes_per_day=2),)


async def test_the_nutrition_is_optional(supplements: SupplementService) -> None:
    whey = await supplements.create(
        ALICE,
        name="Whey",
        dose_amount=Decimal(1),
        dose_unit=DoseUnit.SCOOP,
        intakes_per_day=1,
        nutrition=WHEY,
    )
    assert whey.nutrition == WHEY

    renamed = await supplements.update(ALICE, whey.id, name="Whey vanilla")
    corrected = await supplements.update(ALICE, whey.id, nutrition=replace(WHEY, fiber=Decimal(0)))
    cleared = await supplements.update(ALICE, whey.id, nutrition=None)

    assert renamed.nutrition == WHEY
    assert corrected.nutrition == replace(WHEY, fiber=Decimal(0))
    assert cleared.nutrition is None


async def test_100_g_of_a_supplement_follow_the_limits_of_a_food(
    supplements: SupplementService, work: InMemoryUnitOfWork
) -> None:
    magnesium = await add_magnesium(supplements)
    a_big_sachet = replace(WHEY, energy_kcal=Decimal(1200), carbs=Decimal(250))

    with pytest.raises(InvalidNutritionError):
        await supplements.update(ALICE, magnesium.id, nutrition=replace(WHEY, fat=Decimal(-1)))
    for unit in (DoseUnit.GRAM, DoseUnit.MILLILITER):
        with pytest.raises(InvalidNutritionError):
            await supplements.update(ALICE, magnesium.id, dose_unit=unit, nutrition=a_big_sachet)
    assert work.saved_supplements == {magnesium.id: magnesium}

    edited = await supplements.update(
        ALICE, magnesium.id, dose_unit=DoseUnit.SACHET, nutrition=a_big_sachet
    )
    assert edited.nutrition == a_big_sachet


async def test_changing_the_unit_erases_the_nutrition_unless_it_is_sent_again(
    supplements: SupplementService,
) -> None:
    magnesium = await add_magnesium(supplements)
    await supplements.update(ALICE, magnesium.id, nutrition=WHEY)

    same_unit = await supplements.update(ALICE, magnesium.id, dose_unit=DoseUnit.CAPSULE)
    in_grams = await supplements.update(ALICE, magnesium.id, dose_unit=DoseUnit.GRAM)
    in_scoops = await supplements.update(
        ALICE, magnesium.id, dose_unit=DoseUnit.SCOOP, nutrition=WHEY
    )

    assert same_unit.nutrition == WHEY
    assert in_grams.nutrition is None
    assert in_scoops.nutrition == WHEY


async def test_the_unit_is_locked_once_a_meal_uses_the_supplement(
    supplements: SupplementService, work: InMemoryUnitOfWork
) -> None:
    magnesium = await add_magnesium(supplements)
    meal = a_meal(ALICE, foods=[(RICE, 100)], supplements=[(magnesium, 2)])
    work.saved_foods, work.saved_meals = {RICE.id: RICE}, {meal.id: meal}

    with pytest.raises(DoseUnitInUseError):
        await supplements.update(ALICE, magnesium.id, dose_unit=DoseUnit.GRAM)
    edited = await supplements.update(ALICE, magnesium.id, nutrition=WHEY, dose_amount=Decimal(3))
    assert edited.dose.amount == 3

    await supplements.delete(ALICE, magnesium.id)
    assert work.saved_meals[meal.id].supplements == ()


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_nobody_changes_the_supplement_of_someone_else(
    supplements: SupplementService,
    work: InMemoryUnitOfWork,
    storage: InMemoryImageStorage,
    stranger: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    magnesium = await add_magnesium(supplements)
    await supplements.replace_image(ALICE, magnesium.id, b"photo")
    before = dict(work.saved_supplements), dict(storage.images)

    async def upload(key: str, content: bytes) -> None:
        pytest.fail("the image of a stranger was sent to the storage")

    monkeypatch.setattr(storage, "upload", upload)
    with pytest.raises(ForbiddenError):
        await supplements.update(stranger, magnesium.id, name="Hacked")
    with pytest.raises(ForbiddenError):
        await supplements.replace_image(stranger, magnesium.id, b"another photo")
    with pytest.raises(ForbiddenError):
        await supplements.delete_image(stranger, magnesium.id)

    assert (work.saved_supplements, storage.images) == before


async def test_only_the_owner_and_an_admin_can_delete_a_supplement(
    supplements: SupplementService, work: InMemoryUnitOfWork, storage: InMemoryImageStorage
) -> None:
    magnesium = await add_magnesium(supplements)
    zinc = await add_magnesium(supplements)
    creatine = await add_magnesium(supplements)
    for each in (magnesium, zinc, creatine):
        await supplements.replace_image(ALICE, each.id, b"photo")

    with pytest.raises(ForbiddenError):
        await supplements.delete(BOB, magnesium.id)
    assert len(storage.images) == 3
    await supplements.delete(ALICE, magnesium.id)
    await supplements.delete(ADMIN, zinc.id)

    assert set(work.saved_supplements) == {creatine.id}
    [image] = storage.images
    assert image.startswith(supplement_prefix(ALICE.id, creatine.id))


async def test_nothing_is_deleted_if_the_storage_does_not_answer(
    supplements: SupplementService,
    work: InMemoryUnitOfWork,
    storage: InMemoryImageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    magnesium = await add_magnesium(supplements)

    async def fail(prefix: str) -> None:
        raise ConnectionError("storage unreachable")

    monkeypatch.setattr(storage, "delete_prefix", fail)
    with pytest.raises(ConnectionError):
        await supplements.delete(ALICE, magnesium.id)

    assert set(work.saved_supplements) == {magnesium.id}


async def test_replacing_then_removing_the_image(
    supplements: SupplementService, storage: InMemoryImageStorage
) -> None:
    magnesium = await add_magnesium(supplements)

    first = await supplements.replace_image(ALICE, magnesium.id, b"first")
    second = await supplements.replace_image(ALICE, magnesium.id, b"second")

    assert first != second
    assert second.startswith(ImageSlot.supplement(ALICE.id, magnesium.id).prefix)
    assert storage.images == {second: b"second, 1200 px"}
    assert (await supplements.get(magnesium.id)).image_key == second

    await supplements.delete_image(ALICE, magnesium.id)
    await supplements.delete_image(ALICE, magnesium.id)

    assert storage.images == {}
    assert (await supplements.get(magnesium.id)).image_key is None


async def test_the_owner_goes_from_one_kind_of_image_to_another(
    supplements: SupplementService, storage: InMemoryImageStorage
) -> None:
    magnesium = await add_magnesium(supplements)
    assert magnesium.image_source == ImageSource.AUTOMATIC

    chosen = await supplements.update(ALICE, magnesium.id, default_image="zinc")
    assert (chosen.image_source, chosen.default_image) == (ImageSource.CHOSEN, "zinc")

    # A photo takes the place of what was chosen.
    key = await supplements.replace_image(ALICE, magnesium.id, b"photo")
    photo = await supplements.get(magnesium.id)
    assert (photo.image_source, photo.default_image) == (ImageSource.PHOTO, None)

    # Neither another change nor a choice taken back touches it.
    for changes in (SupplementChanges(name="Mg"), SupplementChanges(default_image=None)):
        assert (await supplements.update(ALICE, magnesium.id, **changes)).image_key == key
    assert set(storage.images) == {key}

    # A choice takes the place of the photo, which nobody can see any more.
    chosen = await supplements.update(ALICE, magnesium.id, default_image="zinc")
    assert (chosen.image_source, chosen.image_key) == (ImageSource.CHOSEN, None)
    assert storage.images == {}

    await supplements.delete_image(ALICE, magnesium.id)
    assert (await supplements.get(magnesium.id)).image_source == ImageSource.AUTOMATIC


async def test_the_photo_stays_when_a_choice_is_not_saved(
    supplements: SupplementService,
    work: InMemoryUnitOfWork,
    storage: InMemoryImageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    magnesium = await add_magnesium(supplements)
    key = await supplements.replace_image(ALICE, magnesium.id, b"photo")

    async def fail() -> None:
        raise ConnectionError("database unreachable")

    monkeypatch.setattr(work, "commit", fail)
    with pytest.raises(ConnectionError):
        await supplements.update(ALICE, magnesium.id, default_image="zinc")

    assert set(storage.images) == {key}


async def test_a_default_image_that_does_not_exist_is_refused(
    supplements: SupplementService, work: InMemoryUnitOfWork
) -> None:
    magnesium = await add_magnesium(supplements)

    with pytest.raises(InvalidInputError):
        await supplements.update(ALICE, magnesium.id, default_image="plutonium")
    with pytest.raises(InvalidInputError):
        await supplements.create(
            ALICE,
            name="Plutonium",
            dose_amount=Decimal(1),
            dose_unit=DoseUnit.CAPSULE,
            intakes_per_day=1,
            default_image="plutonium",
        )

    assert work.saved_supplements == {magnesium.id: magnesium}


async def test_a_choice_that_left_the_catalogue_becomes_automatic_again(
    supplements: SupplementService, work: InMemoryUnitOfWork
) -> None:
    magnesium = await add_magnesium(supplements)
    retired = replace(magnesium, default_image="retired")
    work.saved_supplements[magnesium.id] = retired

    # And it does not prevent anything else from being edited.
    edited = await supplements.update(ALICE, magnesium.id, name="Mg")

    assert (retired.image_source, edited.name) == (ImageSource.AUTOMATIC, "Mg")


async def test_a_supplement_deleted_during_an_upload_leaves_no_image(
    supplements: SupplementService,
    work: InMemoryUnitOfWork,
    storage: InMemoryImageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    magnesium = await add_magnesium(supplements)
    upload = storage.upload

    async def upload_while_it_is_deleted(key: str, content: bytes) -> None:
        await supplements.delete(ALICE, magnesium.id)
        await upload(key, content)

    monkeypatch.setattr(storage, "upload", upload_while_it_is_deleted)
    with pytest.raises(NotFoundError):
        await supplements.replace_image(ALICE, magnesium.id, b"photo")

    assert (work.saved_supplements, storage.images) == ({}, {})


async def test_a_deleted_account_cannot_add_a_supplement(
    supplements: SupplementService, work: InMemoryUnitOfWork
) -> None:
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError, match="User not found"):
        await add_magnesium(supplements)

    assert work.saved_supplements == {}


async def test_the_program_of_a_user(supplements: SupplementService) -> None:
    magnesium = await add_magnesium(supplements)
    zinc = await add_magnesium(supplements)
    await add_magnesium(supplements, BOB)
    edited = await supplements.update(ALICE, magnesium.id, name="Magnesium bisglycinate")

    assert await supplements.of_user(ALICE.id) == [edited, zinc]
    assert await supplements.of_user(ADMIN.id) == []
    with pytest.raises(NotFoundError, match="User not found"):
        await supplements.of_user(uuid4())


async def test_a_supplement_that_does_not_exist(supplements: SupplementService) -> None:
    for attempt in (
        supplements.get(uuid4()),
        supplements.update(ALICE, uuid4(), name="Zinc"),
        supplements.delete(ALICE, uuid4()),
        supplements.replace_image(ALICE, uuid4(), b"photo"),
        supplements.delete_image(ALICE, uuid4()),
    ):
        with pytest.raises(NotFoundError, match="Supplement not found"):
            await attempt


@pytest.mark.parametrize(
    ("now", "today"),
    [
        (datetime(2027, 1, 15, 22, 59, tzinfo=UTC), date(2027, 1, 15)),
        (datetime(2027, 1, 15, 23, 0, tzinfo=UTC), date(2027, 1, 16)),
        (datetime(2027, 7, 15, 21, 59, tzinfo=UTC), date(2027, 7, 15)),
        (datetime(2027, 7, 15, 22, 0, tzinfo=UTC), date(2027, 7, 16)),
    ],
)
def test_today_is_the_date_in_france(clock: FakeClock, now: datetime, today: date) -> None:
    clock.advance(now - clock.now())

    assert clock.today() == today
