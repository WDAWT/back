"""How a user stays logged in: a short access token, renewed with a refresh token used only once."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
REFRESH_TOKEN_LIFETIME = timedelta(days=30)


@dataclass(frozen=True)
class Tokens:
    """What the user receives."""

    access: str = field(repr=False)
    refresh: str = field(repr=False)


@dataclass(frozen=True)
class RefreshToken:
    """What the database keeps of a refresh token."""

    id: UUID
    user_id: UUID
    token_hash: str = field(repr=False)
    created_at: datetime
    expires_at: datetime
