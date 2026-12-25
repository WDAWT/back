from decimal import Decimal
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field

from src.domain.model.nutrition import Nutrition, Totals
from src.entrypoints.api.schemas.base import RequestBody

ENERGY = "Calories, in kcal"
GRAMS = "In grams"
FIBER = "In grams. `null` when the label does not give it"


class NutritionRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {"energy_kcal": 62, "carbs": 4, "protein": 11, "fiber": None, "fat": 0.2}
        }
    )

    energy_kcal: Decimal = Field(description=f"{ENERGY}, with at most 3 decimals")
    carbs: Decimal = Field(description=GRAMS)
    protein: Decimal = Field(description=GRAMS)
    fiber: Decimal | None = Field(default=None, description=FIBER)
    fat: Decimal = Field(description=GRAMS)


def with_nutrition(body: RequestBody) -> dict[str, Any]:
    """What `model_dump` gives, with the nutrition as the use cases expect it."""
    fields = body.model_dump()
    if fields.get("nutrition") is not None:
        fields["nutrition"] = Nutrition(**fields["nutrition"])
    return fields


class NutritionResponse(BaseModel):
    energy_kcal: float = Field(description=ENERGY)
    carbs: float = Field(description=GRAMS)
    protein: float = Field(description=GRAMS)
    fiber: float | None = Field(description=FIBER)
    fat: float = Field(description=GRAMS)

    @classmethod
    def of(cls, nutrition: Nutrition) -> Self:
        return cls(
            energy_kcal=float(nutrition.energy_kcal),
            carbs=float(nutrition.carbs),
            protein=float(nutrition.protein),
            fiber=None if nutrition.fiber is None else float(nutrition.fiber),
            fat=float(nutrition.fat),
        )


class TotalsResponse(BaseModel):
    """Not rounded: round them once, to show them."""

    energy_kcal: float = Field(description=ENERGY)
    carbs: float = Field(description=GRAMS)
    protein: float = Field(description=GRAMS)
    fiber: float = Field(description=GRAMS)
    fat: float = Field(description=GRAMS)
    has_unknown_fiber: bool = Field(
        description="Whether the fiber of something is unknown. There is then at least `fiber`."
    )

    @classmethod
    def of(cls, totals: Totals) -> Self:
        return cls(
            energy_kcal=float(totals.energy_kcal),
            carbs=float(totals.carbs),
            protein=float(totals.protein),
            fiber=float(totals.fiber),
            fat=float(totals.fat),
            has_unknown_fiber=totals.has_unknown_fiber,
        )
