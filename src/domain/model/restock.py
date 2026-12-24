"""What someone buys, and the rules on it."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from src.domain.exceptions import FuturePurchaseError, InvalidQuantityError
from src.domain.model.supplement import MAX_QUANTITY, is_storable


@dataclass(frozen=True)
class Restock:
    id: UUID
    supplement_id: UUID
    purchased_on: date
    # In the unit of the supplement.
    quantity: Decimal
    # Tells which one was entered last: the reminder is about that one.
    created_at: datetime
    # When its reminder was created. Empty until then, so that there is only one.
    reminded_at: datetime | None = None

    def check(self, today: date) -> None:
        """The rules to respect before saving it."""
        if self.purchased_on > today:
            raise FuturePurchaseError
        if not is_storable(self.quantity):
            raise InvalidQuantityError(
                f"The quantity must be more than 0 and at most {MAX_QUANTITY},"
                " with 3 decimals at most."
            )
