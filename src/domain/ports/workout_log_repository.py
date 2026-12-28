from abc import ABC, abstractmethod
from collections.abc import Collection, Mapping, Sequence
from datetime import date
from uuid import UUID

from src.domain.model.chart_data import Lift, Trace
from src.domain.model.page import Page
from src.domain.model.workout import TrainingMethod
from src.domain.model.workout_log import Before, LastTime, WorkoutLog


class WorkoutLogRepository(ABC):
    """A validated workout is always read and written whole. The later of two of the same day is the
    one that was saved last.
    """

    @abstractmethod
    async def get(self, log_id: UUID) -> WorkoutLog | None: ...

    @abstractmethod
    async def lock(self, log_id: UUID) -> WorkoutLog:
        """Reads a validated workout in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def page(
        self,
        owner_id: UUID,
        limit: int,
        offset: int,
        *,
        workout_id: UUID | None = None,
        workout_name: str | None = None,
    ) -> Page[WorkoutLog]:
        """From the newest to the oldest, of all the workouts or of one."""

    @abstractmethod
    async def workout_names(self, owner_id: UUID) -> list[str]:
        """Those of the workouts that were validated, deleted ones included, in alphabetical
        order.
        """

    @abstractmethod
    async def before(self, logs: Sequence[WorkoutLog]) -> Mapping[UUID, Before]:
        """What the owner of these workouts had done before each of them."""

    @abstractmethod
    async def last_times(
        self,
        exercises: Collection[tuple[UUID, TrainingMethod]],
        until: date,
        *,
        before: WorkoutLog | None = None,
    ) -> Mapping[tuple[UUID, TrainingMethod], LastTime]:
        """Up to this day included, with each method or, if it was never done with this one, with
        any other. The exercises that were never done are left out.

        With `before`, as if this validated workout had been done on this day: it is left out, and
        so are those of the same day that were saved after it.
        """

    @abstractmethod
    async def traces(self, owner_id: UUID) -> list[Trace]:
        """Everything a member ever did, in no particular order."""

    @abstractmethod
    async def lifts(self, owner_id: UUID, since: date) -> list[Lift]:
        """What a member did from this day, in the order they did it."""

    @abstractmethod
    async def add(self, log: WorkoutLog) -> None: ...

    @abstractmethod
    async def update(self, log: WorkoutLog) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, log_id: UUID) -> None: ...
