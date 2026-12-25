from decimal import Decimal

from pydantic import BaseModel, field_validator

from src.domain.model.quantity import MAX_QUANTITY


class RequestBody(BaseModel):
    """Base of what the API receives."""

    @field_validator("*", mode="before")
    @classmethod
    def refuse_unusable_text(cls, value: object) -> object:
        # JSON can hold a null character or half of an emoji. PostgreSQL refuses both, and the
        # second one cannot even be encoded: without this check, the answer would be an error 500.
        if isinstance(value, str) and any(c == "\0" or "\ud800" <= c <= "\udfff" for c in value):
            raise ValueError("contains an invalid character")
        return value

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
