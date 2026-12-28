from abc import ABC, abstractmethod
from collections.abc import Collection, Mapping
from uuid import UUID

from src.domain.model.exercise import Exercise, ExerciseSummary


class ExerciseRepository(ABC):
    """The exercises of each member. Those they removed from their list are there too, `hidden`."""

    @abstractmethod
    async def get(self, exercise_id: UUID) -> Exercise | None: ...

    @abstractmethod
    async def lock(self, exercise_id: UUID) -> Exercise:
        """Reads an exercise in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def hold_own(self, owner_id: UUID, exercise_ids: Collection[UUID]) -> list[Exercise]:
        """Reads exercises in order to put them in something else, like `FoodRepository.hold`.

        Those of someone else are left out, and never locked: anyone can find their identifiers in
        the public workouts.
        """

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[Exercise]:
        """All of them, in no particular order."""

    @abstractmethod
    async def lock_all(self, owner_id: UUID) -> list[Exercise]:
        """Reads all the exercises of an owner in order to change them, in no particular order."""

    @abstractmethod
    async def summaries(self, owner_id: UUID) -> list[ExerciseSummary]:
        """The list of an owner, in alphabetical order, without what is `hidden`."""

    @abstractmethod
    async def named(self, owner_id: UUID, names: Collection[str]) -> Mapping[str, Exercise]:
        """The one that has each of these names, whatever its case. Unknown names are left out."""

    @abstractmethod
    async def is_planned(self, exercise_id: UUID) -> bool:
        """Whether a workout contains it."""

    @abstractmethod
    async def was_done(self, exercise_id: UUID) -> bool:
        """Whether a validated workout contains it."""

    @abstractmethod
    async def add(self, exercise: Exercise) -> None:
        """Raises `ExerciseExistsError`."""

    @abstractmethod
    async def update(self, exercise: Exercise) -> None:
        """Only after `lock`. Raises `ExerciseExistsError`."""

    @abstractmethod
    async def replace(self, exercise_id: UUID, by: UUID) -> None:
        """Puts another exercise in its place, in the workouts and in those that were validated."""

    @abstractmethod
    async def delete(self, exercise_id: UUID) -> None:
        """Only when nothing contains it any more. It leaves the charts."""
