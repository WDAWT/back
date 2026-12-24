"""What someone takes, and the rules on what they write about it."""

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from urllib.parse import urlsplit
from uuid import UUID

from src.domain.exceptions import InvalidDoseError, InvalidInputError, InvalidPurchaseUrlError

# The largest number the columns hold. They keep 3 decimals.
MAX_QUANTITY = Decimal("9999999.999")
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

    @property
    def dose(self) -> Dose:
        """The current dose. The previous ones tell what was taken on the days already past."""
        return self.doses[-1]

    def cleaned(self) -> Supplement:
        """Ready to be saved: tidies the texts and checks the rules."""
        _check_dose(self.dose)
        name = _clean_text("name", self.name, 100)
        if name is None:
            raise InvalidInputError("The name cannot be empty.")
        return replace(
            self,
            name=name,
            description=_clean_text("description", self.description, 2000),
            purchase_url=_clean_url(self.purchase_url),
            affiliate_code=_clean_text("affiliate code", self.affiliate_code, 100),
            strength=_clean_text("strength", self.strength, 100),
            timing=_clean_text("timing", self.timing, 200),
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
        ).cleaned()

    def _doses_with(self, new: Dose, unit: DoseUnit) -> tuple[Dose, ...]:
        if unit != self.dose_unit:
            # The previous ones were counted in the old unit.
            return (new,)
        if new == replace(self.dose, starts_on=new.starts_on):
            return self.doses
        # A dose already changed today is replaced, so there is one per day at most.
        return (*(dose for dose in self.doses if dose.starts_on != new.starts_on), new)


def is_storable(quantity: Decimal) -> bool:
    """Otherwise the database would refuse it, or round it without a word."""
    return 0 < quantity <= MAX_QUANTITY and quantity == round(quantity, 3)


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


def _clean_text(field: str, value: str | None, max_length: int) -> str | None:
    """An empty text is the same as no text."""
    text = (value or "").strip()
    if len(text) > max_length:
        raise InvalidInputError(f"The {field} must have at most {max_length} characters.")
    return text or None


def _clean_url(value: str | None) -> str | None:
    """Everyone sees this link: `javascript:` and the like would run code in their browser."""
    url = _clean_text("purchase link", value, 2048)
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
