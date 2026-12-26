from abc import ABC, abstractmethod
from datetime import date


class DailyEmailRepository(ABC):
    """How many e-mails the site has sent each day."""

    @abstractmethod
    async def count(self, day: date) -> int: ...

    @abstractmethod
    async def add_one(self, day: date, limit: int) -> bool:
        """Counts one more e-mail, or returns False if there are already `limit` of them.

        Two transactions cannot count at the same time, so the limit is never exceeded. Call it
        just before the end: the other e-mails wait for this transaction.
        """
