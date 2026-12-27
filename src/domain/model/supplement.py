"""What someone takes, and the rules on what they write about it."""

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from urllib.parse import urlsplit
from uuid import UUID

from src.domain.exceptions import InvalidDoseError, InvalidPurchaseUrlError
from src.domain.model.nutrition import HUNDRED, Nutrition
from src.domain.model.quantity import MAX_QUANTITY, is_storable
from src.domain.model.text import clean_name, clean_text

MAX_INTAKES_PER_DAY = 100
EVERY_DAY = 7


class DoseUnit(StrEnum):
    """What the doses are counted in, and the stock too."""

    CAPSULE = "capsule"
    TABLET = "tablet"
    GRAM = "gram"
    MILLILITER = "milliliter"
    SCOOP = "scoop"
    DROP = "drop"
    SACHET = "sachet"

    @property
    def is_measured(self) -> bool:
        """Nobody eats one gram: like that of a food, its nutrition is then for 100 of them."""
        return self in (DoseUnit.GRAM, DoseUnit.MILLILITER)


@dataclass(frozen=True)
class Dose:
    """How much is taken from a given day on."""

    starts_on: date
    amount: Decimal
    intakes_per_day: int
    days_per_week: int

    @property
    def per_week(self) -> Decimal:
        return self.amount * self.intakes_per_day * self.days_per_week


class SupplementChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is, and `None` clears it."""

    name: str
    description: str | None
    purchase_url: str | None
    affiliate_code: str | None
    strength: str | None
    dose_amount: Decimal
    dose_unit: DoseUnit
    intakes_per_day: int
    days_per_week: int
    timing: str | None
    nutrition: Nutrition | None


@dataclass(frozen=True)
class Supplement:
    id: UUID
    owner_id: UUID
    name: str
    dose_unit: DoseUnit
    # From the oldest to the current one. There is always at least one.
    doses: tuple[Dose, ...]
    created_at: datetime
    updated_at: datetime
    description: str | None = None
    image_key: str | None = None
    purchase_url: str | None = None
    affiliate_code: str | None = None
    # Such as "400 mg per capsule". Used in no calculation.
    strength: str | None = None
    timing: str | None = None
    # Of one `dose_unit`, or of 100 g or 100 ml. Only for those that matter in a meal.
    nutrition: Nutrition | None = None
    # When an e-mail said to buy it again. Empty until then, and once enough of it has been bought.
    restock_emailed_at: datetime | None = None

    @property
    def dose(self) -> Dose:
        """The current dose. The previous ones tell what was taken on the days already past."""
        return self.doses[-1]

    def cleaned(self) -> Supplement:
        """Ready to be saved: tidies the texts and checks the rules."""
        _check_dose(self.dose)
        if self.nutrition is not None:
            self.nutrition.check(for_100=self.dose_unit.is_measured)
        return replace(
            self,
            name=clean_name(self.name),
            description=clean_text("description", self.description, 2000),
            purchase_url=_clean_url(self.purchase_url),
            affiliate_code=clean_text("affiliate code", self.affiliate_code, 100),
            strength=clean_text("strength", self.strength, 100),
            timing=clean_text("timing", self.timing, 200),
        )

    def edited(self, changes: SupplementChanges, today: date) -> Supplement:
        unit = changes.get("dose_unit", self.dose_unit)
        dose = Dose(
            starts_on=today,
            amount=changes.get("dose_amount", self.dose.amount),
            intakes_per_day=changes.get("intakes_per_day", self.dose.intakes_per_day),
            days_per_week=changes.get("days_per_week", self.dose.days_per_week),
        )
        return replace(
            self,
            name=changes.get("name", self.name),
            description=changes.get("description", self.description),
            purchase_url=changes.get("purchase_url", self.purchase_url),
            affiliate_code=changes.get("affiliate_code", self.affiliate_code),
            strength=changes.get("strength", self.strength),
            dose_unit=unit,
            doses=self._doses_with(dose, unit),
            timing=changes.get("timing", self.timing),
            # The former values were for the old unit.
            nutrition=changes.get("nutrition", self.nutrition if unit == self.dose_unit else None),
        ).cleaned()

    def _doses_with(self, new: Dose, unit: DoseUnit) -> tuple[Dose, ...]:
        if unit != self.dose_unit:
            # The previous ones were counted in the old unit.
            return (new,)
        if new == replace(self.dose, starts_on=new.starts_on):
            return self.doses
        # A dose already changed today is replaced, so there is one per day at most.
        return (*(dose for dose in self.doses if dose.starts_on != new.starts_on), new)


def brought_by(nutrition: Nutrition, unit: DoseUnit, quantity: Decimal) -> Nutrition:
    """What a quantity of a supplement brings, from its nutrition and its unit."""
    return nutrition.times(quantity / HUNDRED if unit.is_measured else quantity)


def _check_dose(dose: Dose) -> None:
    if not is_storable(dose.amount):
        raise InvalidDoseError(
            f"The dose must be more than 0 and at most {MAX_QUANTITY}, with 3 decimals at most."
        )
    if not 1 <= dose.intakes_per_day <= MAX_INTAKES_PER_DAY:
        raise InvalidDoseError(
            f"The number of intakes per day must be from 1 to {MAX_INTAKES_PER_DAY}."
        )
    if not 1 <= dose.days_per_week <= EVERY_DAY:
        raise InvalidDoseError(f"The number of days per week must be from 1 to {EVERY_DAY}.")


def _clean_url(value: str | None) -> str | None:
    """Everyone sees this link: `javascript:` and the like would run code in their browser."""
    url = clean_text("purchase link", value, 2048)
    if url is None:
        return None
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and parts.hostname is not None
    except ValueError:
        valid = False
    if not valid or " " in url or not url.isprintable():
        raise InvalidPurchaseUrlError("The purchase link must be a http:// or https:// address.")
    return parts.geturl()
