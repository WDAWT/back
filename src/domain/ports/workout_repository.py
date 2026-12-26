from abc import ABC, abstractmethod
from collections.abc import Collection
from uuid import UUID

from src.domain.model.workout import Workout


class WorkoutRepository(ABC):
    """A workout is always read and written whole, with its tasks."""

    @abstractmethod
    async def get(self, workout_id: UUID) -> Workout | None: ...

    @abstractmethod
    async def lock(self, workout_id: UUID) -> Workout:
        """Reads a workout in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def hold(self, workout_ids: Collection[UUID]) -> list[Workout]:
        """Reads workouts in order to put them in a day, like `FoodRepository.hold`."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[Workout]:
        """From the first added to the last."""

    @abstractmethod
    async def add(self, workout: Workout) -> None: ...

    @abstractmethod
    async def update(self, workout: Workout) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, workout_id: UUID) -> None:
        """Also removes it from the days, which stay."""
