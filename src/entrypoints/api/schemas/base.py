from pydantic import BaseModel, field_validator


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
