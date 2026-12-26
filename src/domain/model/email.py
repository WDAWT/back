"""The e-mails that the site sends, and how many it may send in a day."""

from dataclasses import dataclass, field
from enum import StrEnum

# Under the free plan of the provider, whatever happens: 200 a day.
MAX_DAILY_EMAILS = 100
# Anyone can cause these by creating accounts. The rest is kept for the passwords.
MAX_DAILY_VERIFICATIONS = 60


class Language(StrEnum):
    FRENCH = "fr"
    ENGLISH = "en"


class EmailKind(StrEnum):
    PASSWORD_RESET = "password_reset"  # noqa: S105
    EMAIL_VERIFICATION = "email_verification"
    PASSWORD_CHANGED = "password_changed"  # noqa: S105

    @property
    def daily_limit(self) -> int:
        """Not sent if the site has already sent this many e-mails today, of any kind."""
        return MAX_DAILY_VERIFICATIONS if self is self.EMAIL_VERIFICATION else MAX_DAILY_EMAILS


@dataclass(frozen=True)
class Email:
    kind: EmailKind
    to: str
    username: str
    language: Language
    # Where the button leads. Kept out of repr(), which can end up in logs: it can hold a token.
    url: str = field(repr=False)
