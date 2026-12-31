"""Finds the default image that suits a supplement, from its name and its unit."""

import re
from functools import lru_cache

from src.domain.model.default_image import DEFAULT_IMAGES, NAMED_IMAGES, DefaultImage
from src.domain.model.food import searchable
from src.domain.model.supplement import DoseUnit

_PLAIN = {
    DoseUnit.CAPSULE: "capsules",
    DoseUnit.TABLET: "tablets",
    DoseUnit.GRAM: "powder",
    DoseUnit.SCOOP: "powder",
    DoseUnit.MILLILITER: "liquid",
    DoseUnit.DROP: "liquid",
    DoseUnit.SACHET: "sachets",
}

# Written in several ways inside many names.
_SAME_WORD = {"vit": "vitamine", "vitamin": "vitamine"}
# One letter away from a word of the catalogue, but they mean something else.
_OTHER_WORDS = {"lactose", "proteinee"}


def automatic_image(name: str, unit: DoseUnit) -> DefaultImage:
    """The one that its name finds, or a plain one that shows what is counted."""
    return DEFAULT_IMAGES[image_named(name) or _PLAIN[unit]]


@lru_cache(maxsize=4096)
def image_named(name: str) -> str | None:
    """The `id` of the image that suits a name best.

    "Super Whey Masse" finds "whey" and "whey masse": the second one says more, so it wins. Between
    two that have nothing in common, such as in "Magnésium + B6", the first one named wins.
    """
    typed = _words(name)
    found = [
        (places, image_id)
        for words, image_id in _SEARCHED
        if (places := _places(words, typed)) is not None
    ]
    precise = [each for each in found if not any(each[0] < other for other, _ in found)]
    if not precise:
        return None
    return min(precise, key=lambda each: (min(each[0]), -len(each[0])))[1]


def _words(text: str) -> list[str]:
    """In the singular, with the letters apart from the digits: "Oméga3" is "omega" then "3"."""
    apart = re.sub(r"(?<=[^\W\d])(?=\d)|(?<=\d)(?=[^\W\d])", " ", searchable(text))
    singular = (
        word[:-1] if len(word) >= 5 and word[-1] in "sx" else word for word in apart.split()
    )
    return [_SAME_WORD.get(word, word) for word in singular]


def _places(words: list[str], typed: list[str]) -> frozenset[int] | None:
    """Where each word is in what was typed, or None if one of them is missing."""
    places: list[int] = []
    for word in words:
        # A letter or a number only means something right after the word before it: "B" then "12".
        next_to = len(word) <= 2 and places
        among = [places[-1] + 1] if next_to else range(len(typed))
        place = next(
            (i for i in among if i < len(typed) and i not in places and _is_same(typed[i], word)),
            None,
        )
        if place is None:
            return None
        places.append(place)
    return frozenset(places)


def _is_same(typed: str, word: str) -> bool:
    """Forgives one mistake from 5 letters on, and two from 10 on.

    Never for a word that the catalogue knows: "caféine" and "caséine" differ by one letter.
    """
    if typed == word:
        return True
    if typed in _KNOWN_WORDS or len(word) < 5 or typed[0] != word[0]:
        return False
    allowed = 2 if len(word) >= 10 else 1
    return abs(len(typed) - len(word)) <= allowed and _mistakes(typed, word) <= allowed


def _mistakes(typed: str, word: str) -> int:
    """How many letters are missing, added, wrong, or swapped with the next one."""
    before: list[int] = []
    last = list(range(len(word) + 1))
    for i, letter in enumerate(typed, start=1):
        row = [i]
        for j, expected in enumerate(word, start=1):
            count = min(last[j] + 1, row[-1] + 1, last[j - 1] + (letter != expected))
            if i > 1 and j > 1 and letter == word[j - 2] and typed[i - 2] == expected:
                count = min(count, before[j - 2] + 1)
            row.append(count)
        before, last = last, row
    return last[-1]


def _all_searched() -> list[tuple[list[str], str]]:
    """What finds each image, once each."""
    searched: dict[tuple[str, ...], str] = {}
    for image in NAMED_IMAGES:
        for text in (image.name, image.name_en, *image.keywords):
            words = _words(text)
            searched.setdefault(tuple(words), image.id)
            if len(words) > 1 and all(word.isalpha() for word in words):
                # "Preworkout", "Massgainer".
                searched.setdefault(("".join(words),), image.id)
    return [(list(words), image_id) for words, image_id in searched.items()]


_SEARCHED = _all_searched()
_KNOWN_WORDS = frozenset(word for words, _ in _SEARCHED for word in words) | _OTHER_WORDS
