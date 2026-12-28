"""The numbers that users type: doses, purchases, and what a meal is made of."""

from decimal import Decimal

from src.domain.exceptions import InvalidQuantityError

# The largest number the columns hold. They keep 3 decimals.
MAX_QUANTITY = Decimal("9999999.999")


def is_storable(quantity: Decimal) -> bool:
    """Otherwise the database would refuse it, or round it without a word."""
    return 0 < quantity <= MAX_QUANTITY and quantity == round(quantity, 3)


def check_quantity(quantity: Decimal, name: str = "quantity") -> None:
    if not is_storable(quantity):
        raise InvalidQuantityError(
            f"The {name} must be more than 0 and at most {MAX_QUANTITY}, with 3 decimals at most."
        )
