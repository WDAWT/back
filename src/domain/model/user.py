"""An account, and the rules on what its owner chooses."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import InvalidEmailError, InvalidPasswordError, InvalidUsernameError
from src.domain.model.email import Language
from src.domain.model.restock_list import DEFAULT_THRESHOLD

# The rule browsers apply to e-mail fields, with at least one dot in the domain.
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_EMAIL = re.compile(rf"[a-z0-9.!#$%&'*+/=?^_`{{|}}~-]+@{_LABEL}(?:\.{_LABEL})+")
EMAIL_MAX_LENGTH = 254


class Role(StrEnum):
    USER = "user"
    ADMIN = "admin"


class HealthFrequency(StrEnum):
    """How often a member fills in a health entry."""

    DAILY = "daily"
    WEEKLY = "weekly"


@dataclass(frozen=True)
class User:
    id: UUID
    email: str
    username: str
    # Kept out of repr(), which can end up in logs.
    password_hash: str = field(repr=False)
    roles: frozenset[Role]
    created_at: datetime
    updated_at: datetime
    avatar_key: str | None = None
    background_key: str | None = None
    restock_reminders_enabled: bool = False
    health_frequency: HealthFrequency = HealthFrequency.DAILY
    # For all the health entries, past and future: none has a visibility of its own.
    health_shared: bool = True
    # Only with a confirmed address.
    restock_emails_enabled: bool = False
    # The supplements that run out in this many days, or fewer, are to buy again.
    restock_email_days: int = DEFAULT_THRESHOLD
    # Of the e-mails that the site sends by itself, and of the calendar.
    language: Language = Language.FRENCH
    # Empty until the owner uses a link received at this address.
    email_verified_at: datetime | None = None


@dataclass(frozen=True)
class Profile:
    """A user, and how much they share."""

    user: User
    supplements_count: int
    meals_count: int
    diet_days_count: int


class ProfileChanges(TypedDict, total=False):
    """What users edit in their profile. A missing key changes nothing."""

    username: str
    restock_reminders_enabled: bool
    health_frequency: HealthFrequency
    health_shared: bool


def clean_email(value: str) -> str:
    """The address in lowercase, so that each person has only one account."""
    email = value.strip().lower()
    if len(email) > EMAIL_MAX_LENGTH or not _EMAIL.fullmatch(email):
        raise InvalidEmailError("The e-mail address is not valid.")
    return email


def clean_username(value: str) -> str:
    # The same accented letter can be written in two ways: only one is kept.
    username = unicodedata.normalize("NFC", value.strip())
    if not 3 <= len(username) <= 30 or not username.isprintable():
        raise InvalidUsernameError("The username must have 3 to 30 visible characters.")
    return username


def check_password(value: str) -> None:
    if len(value) < 8:
        raise InvalidPasswordError("The password must have at least 8 characters.")
