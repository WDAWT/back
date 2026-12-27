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
    to: str = field(repr=False)
    # Missing as long as the address is not confirmed. Anyone can type the address of someone else
    # when registering: their username, a link for instance, would reach that person in a genuine
    # e-mail of the site.
    username: str | None
    language: Language
    # Where the button leads. It can hold a token, so repr() leaves it out like the address.
    url: str = field(repr=False)
