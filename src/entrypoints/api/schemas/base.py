from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, field_validator

from src.domain.model.quantity import MAX_QUANTITY


def refuse_unusable(value: object) -> object:
    # JSON can hold a null character or half of an emoji. PostgreSQL refuses both, and the second
    # one cannot even be encoded: without this check, the answer would be an error 500.
    if isinstance(value, str) and any(c == "\0" or "\ud800" <= c <= "\udfff" for c in value):
        raise ValueError("contains an invalid character")
    return value


# For the texts of a list, that `RequestBody` does not look into.
Text = Annotated[str, BeforeValidator(refuse_unusable)]


class RequestBody(BaseModel):
    """Base of what the API receives."""

    @field_validator("*", mode="before")
    @classmethod
    def refuse_unusable_text(cls, value: object) -> object:
        return refuse_unusable(value)

    @field_validator("*", mode="after", check_fields=False)
    @classmethod
    def drop_useless_zeros(cls, value: object) -> object:
        # "1.000…0" with thousands of zeros is 1, but PostgreSQL refuses that many decimals: without
        # this, the answer would be an error 500. Any other number is left to the rules to refuse.
        if (
            isinstance(value, Decimal)
            and -MAX_QUANTITY <= value <= MAX_QUANTITY
            and value == round(value, 3)
        ):
            return round(value, 3)
        return value
