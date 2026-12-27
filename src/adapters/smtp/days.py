"""The days as the e-mails write them. None gives the year: they are less than a year away."""

from datetime import date

from src.domain.model.email import Language
from src.domain.model.notification import MONTHS

WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def short_day(day: date, language: Language) -> str:
    """Such as "25 décembre" or "December 25"."""
    if language is Language.ENGLISH:
        return f"{day:%B} {day.day}"
    return f"{'1er' if day.day == 1 else day.day} {MONTHS[day.month - 1]}"


def long_day(day: date, language: Language) -> str:
    """Such as "vendredi 25 décembre" or "Friday, December 25"."""
    if language is Language.ENGLISH:
        return f"{day:%A}, {short_day(day, language)}"
    return f"{WEEKDAYS[day.weekday()]} {short_day(day, language)}"
