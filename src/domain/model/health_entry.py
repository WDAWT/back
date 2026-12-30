"""How members felt, on a day or during a week."""

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict, Unpack
from uuid import UUID

from src.domain.exceptions import EmptyHealthEntryError, InvalidInputError
from src.domain.model.quantity import is_storable
from src.domain.model.text import clean_text
from src.domain.model.user import HealthFrequency

MAX_WEIGHT_KG = 500
MAX_SCORE = 10
MAX_SLEEP_MINUTES = 24 * 60
# What can still be filled in, the current one included. Whoever forgets one can catch up.
OPEN_DAYS, OPEN_WEEKS = 7, 2


class HealthPeriod(StrEnum):
    DAY = "day"
    WEEK = "week"


class HealthAnswers(TypedDict, total=False):
    """What a member fills in. In a change, a missing field stays as it is."""

    weight_kg: Decimal | None
    sleep_minutes: int | None
    sleep_quality: int | None
    digestion_quality: int | None
    stress_level: int | None
    pain_level: int | None
    fatigue_level: int | None
    has_soreness: bool | None
    soreness_areas: str | None
    notes: str | None


# Health data: kept out of repr(), which can end up in logs.
@dataclass(frozen=True, repr=False)
class HealthEntry:
    """None means that the member did not answer, which is not the same as 0."""

    id: UUID
    owner_id: UUID
    period: HealthPeriod
    # The day, or the Monday of the week.
    starts_on: date
    created_at: datetime
    updated_at: datetime
    # For a week, its average.
    weight_kg: Decimal | None = None
    # For a week, the average of a night.
    sleep_minutes: int | None = None
    # From 0 to 10. For the first two, 10 is the best. For the three others, 0 is none.
    sleep_quality: int | None = None
    digestion_quality: int | None = None
    stress_level: int | None = None
    pain_level: int | None = None
    fatigue_level: int | None = None
    has_soreness: bool | None = None
    soreness_areas: str | None = None
    notes: str | None = None

    def cleaned(self) -> HealthEntry:
        """Ready to be saved: tidies the texts and checks the rules."""
        weight = self.weight_kg
        if weight is not None and not (is_storable(weight) and weight <= MAX_WEIGHT_KG):
            raise InvalidInputError(
                f"The weight must be more than 0 and at most {MAX_WEIGHT_KG} kg, with 3 decimals at"
                " most."
            )
        scores = {
            "sleep quality": self.sleep_quality,
            "digestion quality": self.digestion_quality,
            "stress level": self.stress_level,
            "pain level": self.pain_level,
            "fatigue level": self.fatigue_level,
        }
        _check_range("sleep, in minutes,", self.sleep_minutes, MAX_SLEEP_MINUTES)
        for name, score in scores.items():
            _check_range(name, score, MAX_SCORE)
        areas = clean_text("soreness areas", self.soreness_areas, 500)
        if areas is not None and not self.has_soreness:
            raise InvalidInputError("The areas only go with a soreness.")
        notes = clean_text("notes", self.notes, 2000)
        answers = (weight, self.sleep_minutes, *scores.values(), self.has_soreness, notes)
        if all(answer is None for answer in answers):
            raise EmptyHealthEntryError
        return replace(self, soreness_areas=areas, notes=notes)

    def edited(self, now: datetime, **changes: Unpack[HealthAnswers]) -> HealthEntry:
        """Ready to be saved. The areas disappear with the soreness."""
        if not changes.get("has_soreness", self.has_soreness):
            changes.setdefault("soreness_areas", None)
        return replace(self, **changes, updated_at=now).cleaned()


@dataclass(frozen=True)
class OpenPeriod:
    """A day or a week that can be filled in, with its entry once it is."""

    starts_on: date
    entry: HealthEntry | None


def open_periods(frequency: HealthFrequency, today: date) -> tuple[HealthPeriod, list[date]]:
    """What a member can fill in today: the days or the Mondays, from the newest to the oldest."""
    if frequency is HealthFrequency.DAILY:
        return HealthPeriod.DAY, [today - timedelta(days=n) for n in range(OPEN_DAYS)]
    monday = today - timedelta(days=today.weekday())
    return HealthPeriod.WEEK, [monday - timedelta(weeks=n) for n in range(OPEN_WEEKS)]


def _check_range(name: str, value: int | None, maximum: int) -> None:
    if value is not None and not 0 <= value <= maximum:
        raise InvalidInputError(f"The {name} must be between 0 and {maximum}.")
