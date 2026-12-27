from abc import ABC, abstractmethod

from src.domain.model.email import Email
from src.domain.model.restock_email import RestockEmail


class EmailNotSentError(Exception):
    """Its message says why, and never contains an address or a token: it goes to the logs."""


class Mailer(ABC):
    @abstractmethod
    async def send(self, email: Email | RestockEmail) -> None:
        """Raises `EmailNotSentError`. Can take several seconds: call it after the transaction."""
