from datetime import UTC, datetime, timedelta

from src.domain.ports.clock import Clock


class FakeClock(Clock):
    def __init__(self) -> None:
        self._now = datetime(2027, 1, 15, 12, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, duration: timedelta) -> None:
        self._now += duration
