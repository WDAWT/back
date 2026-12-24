from abc import ABC, abstractmethod
from datetime import date, datetime
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


class Clock(ABC):
    @abstractmethod
    def now(self) -> datetime:
        """The current moment, in UTC."""

    def today(self) -> date:
        """The date in France, which changes one or two hours before the UTC one."""
        return self.now().astimezone(PARIS).date()
