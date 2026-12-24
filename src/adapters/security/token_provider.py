import hashlib
import secrets
from datetime import datetime
from uuid import UUID

import jwt

from src.domain.ports.token_provider import TokenProvider

ALGORITHM = "HS256"


class JwtTokenProvider(TokenProvider):
    def __init__(self, secret: str) -> None:
        self._secret = secret

    def create_access_token(self, user_id: UUID, expires_at: datetime) -> str:
        return jwt.encode({"sub": str(user_id), "exp": expires_at}, self._secret, ALGORITHM)

    def read_access_token(self, token: str, now: datetime) -> UUID | None:
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                # The expiry is checked below, against the clock of the application.
                options={"require": ["sub", "exp"], "verify_exp": False},
            )
        except jwt.InvalidTokenError:
            return None
        return UUID(claims["sub"]) if now.timestamp() < claims["exp"] else None

    def create_refresh_token(self) -> str:
        return secrets.token_urlsafe(32)

    def hash_refresh_token(self, token: str) -> str:
        # A fast hash is enough: unlike a password, the token is random and cannot be guessed.
        return hashlib.sha256(token.encode()).hexdigest()
