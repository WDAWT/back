"""The health entries: their owner fills them in, the other members read them if they are shared."""

from collections.abc import Callable
from datetime import date
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import (
    ForbiddenError,
    HealthPeriodClosedError,
    HealthPrivateError,
    NotFoundError,
)
from src.domain.model.health_entry import (
    HealthAnswers,
    HealthEntry,
    HealthPeriod,
    OpenPeriod,
    open_periods,
)
from src.domain.model.page import Page
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


class HealthEntryService:
    """No role gives a right here: an admin sees and does the same as any other member.

    The entries and the sharing are read in one snapshot. What their owner writes just after they
    stop sharing, or removes just before they share again, can then never slip into an answer.
    """

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def of_user(
        self, viewer: User, user_id: UUID, limit: int, offset: int
    ) -> Page[HealthEntry]:
        """From the newest to the oldest."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            owner = await work.users.get(user_id)
            if owner is None:
                raise NotFoundError("User not found")
            # Before reading any entry: the time of a refusal would tell how many there are.
            if not _can_read(viewer, owner):
                raise HealthPrivateError
            return await work.health_entries.page(user_id, limit, offset)

    async def get(self, viewer: User, entry_id: UUID) -> HealthEntry:
        """A private entry gives the same answer as one that does not exist."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            entry = await work.health_entries.get(entry_id)
            # Reads a user in both cases, so that they take the same time.
            owner = await work.users.get(entry_id if entry is None else entry.owner_id)
        if entry is None or owner is None or not _can_read(viewer, owner):
            raise NotFoundError("Health entry not found")
        return entry

    async def to_fill_in(self, user: User) -> tuple[HealthPeriod, list[OpenPeriod]]:
        """What this member can fill in today, from the newest to the oldest."""
        period, days = open_periods(user.health_frequency, self._clock.today())
        async with self._unit_of_work() as work:
            entries = await work.health_entries.starting_on(user.id, period, days)
        by_day = {entry.starts_on: entry for entry in entries}
        return period, [OpenPeriod(day, by_day.get(day)) for day in days]

    async def create(
        self,
        owner: User,
        *,
        period: HealthPeriod,
        starts_on: date,
        **answers: Unpack[HealthAnswers],
    ) -> HealthEntry:
        now = self._clock.now()
        entry = HealthEntry(
            id=uuid4(),
            owner_id=owner.id,
            period=period,
            starts_on=starts_on,
            created_at=now,
            updated_at=now,
            **answers,
        ).cleaned()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started. The frequency
            # cannot change meanwhile either.
            locked = await work.users.lock(owner.id)
            open_period, days = open_periods(locked.health_frequency, self._clock.today())
            if period is not open_period or starts_on not in days:
                raise HealthPeriodClosedError
            await work.health_entries.add(entry)
            await work.commit()
        return entry

    async def update(
        self, user: User, entry_id: UUID, **changes: Unpack[HealthAnswers]
    ) -> HealthEntry:
        """Whatever its age: only a new entry has to be recent."""
        # Before locking anything that belongs to someone else.
        _check_owner(await self.get(user, entry_id), user)
        async with self._unit_of_work() as work:
            entry = await work.health_entries.lock(entry_id)
            updated = entry.edited(self._clock.now(), **changes)
            await work.health_entries.update(updated)
            await work.commit()
        return updated

    async def delete(self, user: User, entry_id: UUID) -> None:
        _check_owner(await self.get(user, entry_id), user)
        async with self._unit_of_work() as work:
            await work.health_entries.lock(entry_id)
            await work.health_entries.delete(entry_id)
            await work.commit()


def _can_read(viewer: User, owner: User) -> bool:
    return owner.health_shared or viewer.id == owner.id


def _check_owner(entry: HealthEntry, user: User) -> None:
    if entry.owner_id != user.id:
        raise ForbiddenError("This health entry belongs to someone else.")
