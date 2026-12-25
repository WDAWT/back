from datetime import date
from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.stock import Stock
from src.domain.model.supplement import EVERY_DAY, DoseUnit, Supplement
from src.domain.services.images import ImageService
from src.entrypoints.api.schemas.base import RequestBody
from src.entrypoints.api.schemas.nutrition import NutritionRequest, NutritionResponse

NAME = "1 to 100 characters"
DESCRIPTION = "At most 2000 characters"
PURCHASE_URL = "Where to buy it: a http:// or https:// address, public"
AFFILIATE_CODE = "Code to give when buying it, public, at most 100 characters"
STRENGTH = "Free text such as the milligrams per capsule, at most 100 characters"
DOSE_AMOUNT = "Quantity per intake, in `dose_unit`, with at most 3 decimals"
DOSE_UNIT = "What the doses and the stock are counted in"
INTAKES_PER_DAY = "Number of intakes on a day it is taken, from 1 to 100"
DAYS_PER_WEEK = "Number of days it is taken each week, from 1 to 7"
TIMING = "Free text such as the moments of the day, at most 200 characters"
NUTRITION = (
    "What it brings to a meal: for one `dose_unit`, or for 100 g or 100 ml when it is counted in"
    " grams or in milliliters. `null` when it does not matter."
)


class CreateSupplementRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Magnésium",
                "dose_amount": 2,
                "dose_unit": "capsule",
                "intakes_per_day": 2,
                "strength": "400 mg par gélule",
                "timing": "au réveil et au coucher",
                "purchase_url": "https://example.com/magnesium",
            }
        }
    )

    name: str = Field(description=NAME)
    dose_amount: Decimal = Field(description=DOSE_AMOUNT)
    dose_unit: DoseUnit = Field(description=DOSE_UNIT)
    intakes_per_day: int = Field(description=INTAKES_PER_DAY)
    days_per_week: int = Field(default=EVERY_DAY, description=DAYS_PER_WEEK)
    description: str | None = Field(default=None, description=DESCRIPTION)
    purchase_url: str | None = Field(default=None, description=PURCHASE_URL)
    affiliate_code: str | None = Field(default=None, description=AFFILIATE_CODE)
    strength: str | None = Field(default=None, description=STRENGTH)
    timing: str | None = Field(default=None, description=TIMING)
    nutrition: NutritionRequest | None = Field(default=None, description=NUTRITION)


class EditSupplementRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"dose_amount": 3}})

    name: str | MISSING = Field(default=MISSING, description=NAME)
    dose_amount: Decimal | MISSING = Field(default=MISSING, description=DOSE_AMOUNT)
    dose_unit: DoseUnit | MISSING = Field(default=MISSING, description=DOSE_UNIT)
    intakes_per_day: int | MISSING = Field(default=MISSING, description=INTAKES_PER_DAY)
    days_per_week: int | MISSING = Field(default=MISSING, description=DAYS_PER_WEEK)
    description: str | MISSING | None = Field(default=MISSING, description=DESCRIPTION)
    purchase_url: str | MISSING | None = Field(default=MISSING, description=PURCHASE_URL)
    affiliate_code: str | MISSING | None = Field(default=MISSING, description=AFFILIATE_CODE)
    strength: str | MISSING | None = Field(default=MISSING, description=STRENGTH)
    timing: str | MISSING | None = Field(default=MISSING, description=TIMING)
    nutrition: NutritionRequest | MISSING | None = Field(default=MISSING, description=NUTRITION)


class SupplementResponse(BaseModel):
    """Public: never add the restocks, the stock or the reminders here."""

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    image_url: str | None
    purchase_url: str | None
    affiliate_code: str | None
    strength: str | None
    dose_amount: float = Field(description=DOSE_AMOUNT)
    dose_unit: DoseUnit
    intakes_per_day: int
    days_per_week: int
    timing: str | None
    nutrition: NutritionResponse | None = Field(description=NUTRITION)

    @classmethod
    def of(cls, supplement: Supplement, images: ImageService) -> Self:
        nutrition = supplement.nutrition
        return cls(
            id=supplement.id,
            owner_id=supplement.owner_id,
            name=supplement.name,
            description=supplement.description,
            image_url=images.url(supplement.image_key),
            purchase_url=supplement.purchase_url,
            affiliate_code=supplement.affiliate_code,
            strength=supplement.strength,
            # A JSON number holds these values exactly: they have 10 digits at most.
            dose_amount=float(supplement.dose.amount),
            dose_unit=supplement.dose_unit,
            intakes_per_day=supplement.dose.intakes_per_day,
            days_per_week=supplement.dose.days_per_week,
            timing=supplement.timing,
            nutrition=None if nutrition is None else NutritionResponse.of(nutrition),
        )


class MySupplement(SupplementResponse):
    """Only for its owner."""

    estimated_stock: float | None = Field(
        description="What should be left today, in `dose_unit`. `null` until a first purchase."
    )
    runs_out_on: date | None = Field(
        description="First day without enough left, possibly past. `null` until a first purchase."
    )

    @classmethod
    def with_stock(cls, supplement: Supplement, stock: Stock | None, images: ImageService) -> Self:
        return cls(
            **SupplementResponse.of(supplement, images).model_dump(),
            estimated_stock=None if stock is None else float(stock.left),
            runs_out_on=None if stock is None else stock.runs_out_on,
        )
