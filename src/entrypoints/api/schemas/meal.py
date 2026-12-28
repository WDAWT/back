from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.meal import MAX_ITEMS, Meal, MealSupplement
from src.domain.model.supplement import DoseUnit
from src.domain.services.images import ImageService
from src.entrypoints.api.schemas.base import RequestBody
from src.entrypoints.api.schemas.food import FoodResponse
from src.entrypoints.api.schemas.nutrition import NutritionResponse, TotalsResponse

NAME = "1 to 100 characters"
DESCRIPTION = "At most 2000 characters, such as the recipe"
QUANTITY = "More than 0, with at most 3 decimals"
FOODS = "In the order to show. Each food once, from the catalogue or created by you."
SUPPLEMENTS = f"In the order to show. Each one once, from your program. At most {MAX_ITEMS} in all."
WHOLE = "Replaces the whole list."
EXAMPLE_ID = "3fa85f64-5717-4562-b3fc-2c963f66afa6"


class FoodAmountRequest(RequestBody):
    food_id: UUID
    quantity: Decimal = Field(description=f"In the `unit` of the food. {QUANTITY}")
    pieces: Decimal | None = Field(
        default=None,
        description="How many pieces make this quantity: 3 eggs of 50 g are `quantity` 150 and"
        f" `pieces` 3. {QUANTITY}. `null` when it was weighed",
    )


class SupplementAmountRequest(RequestBody):
    supplement_id: UUID
    quantity: Decimal = Field(description=f"In the `dose_unit` of the supplement. {QUANTITY}")


class CreateMealRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Poulet, riz et haricots",
                "foods": [{"food_id": EXAMPLE_ID, "quantity": 200}],
            }
        }
    )

    name: str = Field(description=NAME)
    description: str | None = Field(default=None, description=DESCRIPTION)
    foods: list[FoodAmountRequest] = Field(default=[], max_length=MAX_ITEMS, description=FOODS)
    supplements: list[SupplementAmountRequest] = Field(
        default=[], max_length=MAX_ITEMS, description=SUPPLEMENTS
    )


class EditMealRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"name": "Poulet, riz et brocoli"}})

    name: str | MISSING = Field(default=MISSING, description=NAME)
    description: str | MISSING | None = Field(default=MISSING, description=DESCRIPTION)
    foods: list[FoodAmountRequest] | MISSING = Field(
        default=MISSING, max_length=MAX_ITEMS, description=f"{WHOLE} {FOODS}"
    )
    supplements: list[SupplementAmountRequest] | MISSING = Field(
        default=MISSING, max_length=MAX_ITEMS, description=f"{WHOLE} {SUPPLEMENTS}"
    )


class MealFoodResponse(BaseModel):
    quantity: float = Field(description="In the `unit` of the food, even when it was counted")
    pieces: float | None = Field(
        description="How many pieces make this quantity. `null` when it was weighed"
    )
    food: FoodResponse


class SupplementOfMeal(BaseModel):
    """Public: never add the doses, the restocks or the stock here."""

    id: UUID
    name: str
    image_url: str | None
    dose_unit: DoseUnit
    nutrition: NutritionResponse | None = Field(
        description="For one `dose_unit`, or for 100 g or 100 ml"
    )


class MealSupplementResponse(BaseModel):
    quantity: float = Field(description="In the `dose_unit` of the supplement")
    supplement: SupplementOfMeal

    @classmethod
    def of(cls, taken: MealSupplement, images: ImageService) -> Self:
        nutrition = taken.unit_nutrition
        return cls(
            quantity=float(taken.quantity),
            supplement=SupplementOfMeal(
                id=taken.supplement_id,
                name=taken.name,
                image_url=images.url(taken.image_key),
                dose_unit=taken.dose_unit,
                nutrition=None if nutrition is None else NutritionResponse.of(nutrition),
            ),
        )


class MealResponse(BaseModel):
    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    foods: list[MealFoodResponse]
    supplements: list[MealSupplementResponse]
    totals: TotalsResponse

    @classmethod
    def of(cls, meal: Meal, images: ImageService) -> Self:
        return cls(
            id=meal.id,
            owner_id=meal.owner_id,
            name=meal.name,
            description=meal.description,
            foods=[
                MealFoodResponse(
                    quantity=float(each.quantity),
                    pieces=None if each.pieces is None else float(each.pieces),
                    food=FoodResponse.of(each.food),
                )
                for each in meal.foods
            ],
            supplements=[MealSupplementResponse.of(each, images) for each in meal.supplements],
            totals=TotalsResponse.of(meal.totals),
        )
