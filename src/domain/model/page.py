from dataclasses import dataclass


@dataclass(frozen=True)
class Page[Item]:
    """A part of a list that can be too long to be sent at once."""

    items: list[Item]
    # Length of the whole list.
    total: int
