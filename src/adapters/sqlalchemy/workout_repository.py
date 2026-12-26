from collections.abc import Iterable
from uuid import UUID, uuid4

from sqlalchemy import select

from src.adapters.sqlalchemy.models import (
    WorkoutExerciseRow,
    WorkoutRow,
    WorkoutSetRow,
    WorkoutTaskRow,
)
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.workout import Exercise, ExerciseSet, TrainingMethod, Workout, WorkoutTask
from src.domain.ports.workout_repository import WorkoutRepository


class SqlAlchemyWorkoutRepository(SqlAlchemyRepository[Workout, WorkoutRow], WorkoutRepository):
    row_type = WorkoutRow
    not_found = "Workout not found"

    async def of_owner(self, owner_id: UUID) -> list[Workout]:
        rows = await self._session.scalars(
            select(WorkoutRow)
            .where(WorkoutRow.owner_id == owner_id)
            .order_by(WorkoutRow.created_at, WorkoutRow.id)
        )
        return [self._to_entity(row) for row in rows]

    async def update(self, entity: Workout) -> None:
        # The one that `lock` read, so without another query.
        row = await self._session.get_one(WorkoutRow, entity.id)
        if self._to_entity(row).tasks != entity.tasks:
            # In two steps, because the new tasks take the positions of the former ones.
            row.tasks = []
            await self._write()
            row.tasks = _to_rows(entity.tasks)
        row.name = entity.name
        row.description = entity.description
        row.updated_at = entity.updated_at
        await self._write()

    def _to_row(self, entity: Workout) -> WorkoutRow:
        return WorkoutRow(
            id=entity.id,
            owner_id=entity.owner_id,
            name=entity.name,
            description=entity.description,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            tasks=_to_rows(entity.tasks),
        )

    def _to_entity(self, row: WorkoutRow) -> Workout:
        return to_workout(row)


def _to_rows(tasks: Iterable[WorkoutTask]) -> list[WorkoutTaskRow]:
    return [
        WorkoutTaskRow(
            id=uuid4(),
            position=position,
            method=task.method,
            rounds=task.rounds,
            rest_seconds=task.rest_seconds,
            exercises=[
                WorkoutExerciseRow(
                    id=uuid4(),
                    position=rank,
                    name=exercise.name,
                    sets=[
                        WorkoutSetRow(
                            position=number,
                            weight_kg=each.weight_kg,
                            reps=each.reps,
                            rest_seconds=each.rest_seconds,
                        )
                        for number, each in enumerate(exercise.sets, start=1)
                    ],
                )
                for rank, exercise in enumerate(task.exercises, start=1)
            ],
        )
        for position, task in enumerate(tasks, start=1)
    ]


def to_workout(row: WorkoutRow) -> Workout:
    return Workout(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        description=row.description,
        created_at=row.created_at,
        updated_at=row.updated_at,
        tasks=tuple(
            WorkoutTask(
                method=TrainingMethod(task.method),
                rounds=task.rounds,
                rest_seconds=task.rest_seconds,
                exercises=tuple(
                    Exercise(
                        name=exercise.name,
                        sets=tuple(
                            ExerciseSet(
                                reps=each.reps,
                                weight_kg=each.weight_kg,
                                rest_seconds=each.rest_seconds,
                            )
                            for each in exercise.sets
                        ),
                    )
                    for exercise in task.exercises
                ),
            )
            for task in row.tasks
        ),
    )
