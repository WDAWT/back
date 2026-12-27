"""What becomes of the texts that users type."""

import re

from src.domain.exceptions import InvalidInputError

# What cannot be printed, and what starts a new line.
_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def one_line(text: str) -> str:
    """For what a line break would cut in two, such as the subject of an e-mail."""
    return " ".join(_CONTROLS.sub(" ", text).split())


def clean_text(field: str, value: str | None, max_length: int) -> str | None:
    """An empty text is the same as no text."""
    text = (value or "").strip()
    if len(text) > max_length:
        raise InvalidInputError(f"The {field} must have at most {max_length} characters.")
    return text or None


def clean_required(field: str, value: str, max_length: int) -> str:
    text = clean_text(field, value, max_length)
    if text is None:
        raise InvalidInputError(f"The {field} cannot be empty.")
    return text


def clean_name(value: str) -> str:
    return clean_required("name", value, 100)
