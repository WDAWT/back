from abc import ABC, abstractmethod

from src.domain.model.email import Email


class EmailNotSentError(Exception):
    """Its message says why, and never contains an address or a token: it goes to the logs."""


class Mailer(ABC):
    @abstractmethod
    async def send(self, email: Email) -> None:
        """Raises `EmailNotSentError`. Can take several seconds: call it after the transaction."""
