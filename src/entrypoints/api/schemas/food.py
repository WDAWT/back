from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.food import Food, FoodUnit
from src.entrypoints.api.schemas.base import RequestBody
from src.entrypoints.api.schemas.nutrition import NutritionRequest, NutritionResponse

NAME = "1 to 100 characters"
UNIT = "What it is measured in"
PIECE = (
    "What one piece weighs, such as an egg, in the `unit` of the food. More than 0, with at most 3"
    " decimals. `null` when it is not counted"
)
NUTRITION = "For 100 g or 100 ml: at most 900 kcal, and at most 100 g of each"


class CreateFoodRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Skyr nature",
                "unit": "gram",
                "nutrition": {
                    "energy_kcal": 62,
                    "carbs": 4,
                    "protein": 11,
                    "fiber": None,
                    "fat": 0.2,
                },
            }
        }
    )

    name: str = Field(description=NAME)
    unit: FoodUnit = Field(description=UNIT)
    nutrition: NutritionRequest = Field(description=NUTRITION)
    piece_weight: Decimal | None = Field(default=None, description=PIECE)


class EditFoodRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"name": "Skyr vanille"}})

    name: str | MISSING = Field(default=MISSING, description=NAME)
    unit: FoodUnit | MISSING = Field(default=MISSING, description=UNIT)
    nutrition: NutritionRequest | MISSING = Field(default=MISSING, description=NUTRITION)
    piece_weight: Decimal | MISSING | None = Field(default=MISSING, description=PIECE)


class FoodResponse(BaseModel):
    id: UUID
    owner_id: UUID | None = Field(description="`null` for a food of the catalogue")
    name: str
    name_en: str | None = Field(description="Only in the catalogue")
    unit: FoodUnit
    nutrition: NutritionResponse = Field(description="For 100 g or 100 ml")
    piece_weight: float | None = Field(
        description="What one piece usually weighs, in the `unit`, to suggest it. `null` if unknown"
    )

    @classmethod
    def of(cls, food: Food) -> Self:
        return cls(
            id=food.id,
            owner_id=food.owner_id,
            name=food.name,
            name_en=food.name_en,
            unit=food.unit,
            nutrition=NutritionResponse.of(food.nutrition),
            piece_weight=None if food.piece_weight is None else float(food.piece_weight),
        )
