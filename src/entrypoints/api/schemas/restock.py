from datetime import date
from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domain.model.restock import Restock
from src.entrypoints.api.schemas.base import RequestBody

PURCHASED_ON = "Day of the purchase"
QUANTITY = "Quantity bought, in the `dose_unit` of the supplement"


class CreateRestockRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"example": {"purchased_on": "2026-12-01", "quantity": 120}}
    )

    purchased_on: date = Field(description=f"{PURCHASED_ON}, today at the latest")
    quantity: Decimal = Field(description=f"{QUANTITY}, with at most 3 decimals")


class RestockResponse(BaseModel):
    id: UUID
    purchased_on: date = Field(description=PURCHASED_ON)
    quantity: float = Field(description=QUANTITY)

    @classmethod
    def of(cls, restock: Restock) -> Self:
        return cls(
            id=restock.id, purchased_on=restock.purchased_on, quantity=float(restock.quantity)
        )
