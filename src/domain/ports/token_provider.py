from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID


class TokenProvider(ABC):
    @abstractmethod
    def create_access_token(self, user_id: UUID, expires_at: datetime) -> str:
        """Signed, so that nobody can change the user it names."""

    @abstractmethod
    def read_access_token(self, token: str, now: datetime) -> UUID | None:
        """The id of the user, or None if the token is forged or expired."""

    @abstractmethod
    def create_secret_token(self) -> str:
        """Random, and too long to be guessed: a refresh token, or the one of a link."""

    @abstractmethod
    def hash_secret_token(self, token: str) -> str:
        """What the database stores, so that reading it gives no usable token."""
