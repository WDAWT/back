"""The links sent by e-mail: each one works once, for a short time."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

HOUR, DAY = timedelta(hours=1), timedelta(days=1)

# For each account, all purposes together.
MAX_LINKS_AN_HOUR = 3
MAX_LINKS_A_DAY = 5

# Starts the tokens that the maintainer gives by hand. The hash covers it, so nobody can add it to
# a token or take it away.
MANUAL_PREFIX = "manual."


class LinkPurpose(StrEnum):
    PASSWORD_RESET = "password_reset"  # noqa: S105
    EMAIL_VERIFICATION = "email_verification"

    @property
    def lifetime(self) -> timedelta:
        return HOUR if self is self.PASSWORD_RESET else DAY

    @property
    def page(self) -> str:
        """The page of the site that uses the token."""
        return "/reset-password" if self is self.PASSWORD_RESET else "/confirm-email"


@dataclass(frozen=True)
class EmailLink:
    """What the database keeps of a link."""

    id: UUID
    user_id: UUID
    purpose: LinkPurpose
    token_hash: str = field(repr=False)
    created_at: datetime
    expires_at: datetime
