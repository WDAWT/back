from datetime import date
from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.health_entry import HealthEntry, HealthPeriod, OpenPeriod
from src.domain.model.page import Page
from src.entrypoints.api.schemas.base import RequestBody

STARTS_ON = "The day, or the Monday of the week"
WEIGHT_KG = (
    "In kilograms. More than 0 and at most 500, with at most 3 decimals. For a week, its average"
)
SLEEP_MINUTES = "Time slept, from 0 to 1440. For a week, the average of a night"
SLEEP_QUALITY = "From 0, poor, to 10, excellent"
DIGESTION_QUALITY = "From 0, poor, to 10, excellent"
STRESS_LEVEL = "Stress and anxiety, from 0, none, to 10, very high"
PAIN_LEVEL = "From 0, none, to 10, very strong"
FATIGUE_LEVEL = "From 0, none, to 10, very strong"
HAS_SORENESS = "Whether some muscles are sore"
SORENESS_AREAS = "Free text, at most 500 characters. Only when `has_soreness` is true."
NOTES = "Free text, at most 2000 characters"


class CreateHealthEntryRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "period": "day",
                "starts_on": "2026-12-24",
                "weight_kg": 72.4,
                "sleep_minutes": 440,
                "sleep_quality": 7,
                "stress_level": 3,
                "has_soreness": True,
                "soreness_areas": "Jambes, bas du dos",
            }
        }
    )

    period: HealthPeriod = Field(description="The one of your `health_frequency`")
    starts_on: date = Field(description=STARTS_ON)
    weight_kg: Decimal | None = Field(default=None, description=WEIGHT_KG)
    sleep_minutes: int | None = Field(default=None, description=SLEEP_MINUTES)
    sleep_quality: int | None = Field(default=None, description=SLEEP_QUALITY)
    digestion_quality: int | None = Field(default=None, description=DIGESTION_QUALITY)
    stress_level: int | None = Field(default=None, description=STRESS_LEVEL)
    pain_level: int | None = Field(default=None, description=PAIN_LEVEL)
    fatigue_level: int | None = Field(default=None, description=FATIGUE_LEVEL)
    has_soreness: bool | None = Field(default=None, description=HAS_SORENESS)
    soreness_areas: str | None = Field(default=None, description=SORENESS_AREAS)
    notes: str | None = Field(default=None, description=NOTES)


class EditHealthEntryRequest(RequestBody):
    """`null` takes an answer back."""

    model_config = ConfigDict(json_schema_extra={"example": {"sleep_quality": 8}})

    weight_kg: Decimal | MISSING | None = Field(default=MISSING, description=WEIGHT_KG)
    sleep_minutes: int | MISSING | None = Field(default=MISSING, description=SLEEP_MINUTES)
    sleep_quality: int | MISSING | None = Field(default=MISSING, description=SLEEP_QUALITY)
    digestion_quality: int | MISSING | None = Field(default=MISSING, description=DIGESTION_QUALITY)
    stress_level: int | MISSING | None = Field(default=MISSING, description=STRESS_LEVEL)
    pain_level: int | MISSING | None = Field(default=MISSING, description=PAIN_LEVEL)
    fatigue_level: int | MISSING | None = Field(default=MISSING, description=FATIGUE_LEVEL)
    has_soreness: bool | MISSING | None = Field(
        default=MISSING, description=f"{HAS_SORENESS}. Anything but true also clears the areas."
    )
    soreness_areas: str | MISSING | None = Field(default=MISSING, description=SORENESS_AREAS)
    notes: str | MISSING | None = Field(default=MISSING, description=NOTES)


class HealthEntryResponse(BaseModel):
    """`null` means that there is no answer, which is not the same as 0."""

    id: UUID
    owner_id: UUID
    period: HealthPeriod
    starts_on: date = Field(description=STARTS_ON)
    weight_kg: float | None = Field(description=WEIGHT_KG)
    sleep_minutes: int | None = Field(description=SLEEP_MINUTES)
    sleep_quality: int | None = Field(description=SLEEP_QUALITY)
    digestion_quality: int | None = Field(description=DIGESTION_QUALITY)
    stress_level: int | None = Field(description=STRESS_LEVEL)
    pain_level: int | None = Field(description=PAIN_LEVEL)
    fatigue_level: int | None = Field(description=FATIGUE_LEVEL)
    has_soreness: bool | None = Field(description=HAS_SORENESS)
    soreness_areas: str | None
    notes: str | None

    @classmethod
    def of(cls, entry: HealthEntry) -> Self:
        return cls(
            id=entry.id,
            owner_id=entry.owner_id,
            period=entry.period,
            starts_on=entry.starts_on,
            weight_kg=None if entry.weight_kg is None else float(entry.weight_kg),
            sleep_minutes=entry.sleep_minutes,
            sleep_quality=entry.sleep_quality,
            digestion_quality=entry.digestion_quality,
            stress_level=entry.stress_level,
            pain_level=entry.pain_level,
            fatigue_level=entry.fatigue_level,
            has_soreness=entry.has_soreness,
            soreness_areas=entry.soreness_areas,
            notes=entry.notes,
        )


class HealthEntriesPage(BaseModel):
    items: list[HealthEntryResponse]
    total: int = Field(description="Number of entries of this member, all pages included")

    @classmethod
    def of(cls, page: Page[HealthEntry]) -> Self:
        return cls(items=[HealthEntryResponse.of(entry) for entry in page.items], total=page.total)


class OpenHealthPeriod(BaseModel):
    starts_on: date = Field(description=STARTS_ON)
    entry: HealthEntryResponse | None = Field(description="`null` until you fill it in")


class HealthPeriodsResponse(BaseModel):
    period: HealthPeriod = Field(description="The one of your `health_frequency`")
    items: list[OpenHealthPeriod] = Field(
        description="From the newest to the oldest. The first one is today, or this week."
    )

    @classmethod
    def of(cls, period: HealthPeriod, items: list[OpenPeriod]) -> Self:
        return cls(
            period=period,
            items=[
                OpenHealthPeriod(
                    starts_on=each.starts_on,
                    entry=None if each.entry is None else HealthEntryResponse.of(each.entry),
                )
                for each in items
            ],
        )
