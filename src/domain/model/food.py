"""What meals are made of, and how it is found.

Most foods come from the catalogue, which nobody edits. The others belong to the user who typed
them.
"""

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.model.nutrition import HUNDRED, Nutrition
from src.domain.model.quantity import check_quantity
from src.domain.model.text import clean_name


class FoodUnit(StrEnum):
    """What a food is measured in. Its nutrition is for 100 of them."""

    GRAM = "gram"
    MILLILITER = "milliliter"


class FoodChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is, and `None` clears it."""

    name: str
    unit: FoodUnit
    nutrition: Nutrition
    piece_weight: Decimal | None


@dataclass(frozen=True)
class Food:
    id: UUID
    name: str
    unit: FoodUnit
    nutrition: Nutrition
    created_at: datetime
    updated_at: datetime
    # Nobody owns the foods of the catalogue. They have a code instead.
    owner_id: UUID | None = None
    ciqual_code: str | None = None
    # Only in the catalogue: what users type is never translated.
    name_en: str | None = None
    # Of one egg or one banana, in the unit of the food. Only what a meal suggests: it keeps its own
    # quantities. None when nobody counts it, or when nobody said it.
    piece_weight: Decimal | None = None

    @property
    def search_text(self) -> str:
        return searchable(f"{self.name} {self.name_en or ''}")

    def cleaned(self) -> Food:
        """Ready to be saved: tidies the name and checks the rules."""
        self.nutrition.check(for_100=True)
        if self.piece_weight is not None:
            check_quantity(self.piece_weight, "weight of a piece")
        return replace(self, name=clean_name(self.name))

    def edited(self, changes: FoodChanges) -> Food:
        return replace(self, **changes).cleaned()

    def brings(self, quantity: Decimal) -> Nutrition:
        return self.nutrition.times(quantity / HUNDRED)


def searchable(text: str) -> str:
    """Its words in lowercase, without accents or punctuation, separated by one space.

    The catalogue was written with this function: changing it takes a migration.
    """
    text = text.lower().replace("œ", "oe").replace("æ", "ae").replace("ß", "ss")
    letters = (c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", " ", "".join(letters)).strip()


def search_words(text: str) -> list[set[str]]:
    """What the words of a name can start with, for each word typed.

    A plural also finds its singular: "haricots" finds "haricot vert".
    """
    return [
        {word, word[:-1]} if len(word) >= 5 and word[-1] in "sx" else {word}
        for word in searchable(text).split()
    ]
