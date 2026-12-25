"""What becomes of the texts that users type."""

from src.domain.exceptions import InvalidInputError


def clean_text(field: str, value: str | None, max_length: int) -> str | None:
    """An empty text is the same as no text."""
    text = (value or "").strip()
    if len(text) > max_length:
        raise InvalidInputError(f"The {field} must have at most {max_length} characters.")
    return text or None


def clean_name(value: str) -> str:
    name = clean_text("name", value, 100)
    if name is None:
        raise InvalidInputError("The name cannot be empty.")
    return name
