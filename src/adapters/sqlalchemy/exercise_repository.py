from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from typing import ClassVar
from uuid import UUID

from sqlalchemy import ARRAY, String, cast, exists, func, select, update
from sqlalchemy.dialects.postgresql import distinct_on

from src.adapters.sqlalchemy.models import (
    ExerciseRow,
    WorkoutExerciseRow,
    WorkoutLogExerciseRow,
    WorkoutLogRow,
    WorkoutLogSetRow,
    WorkoutRow,
    WorkoutTaskRow,
)
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.exceptions import ExerciseExistsError
from src.domain.model.exercise import Exercise, ExerciseSummary, LoggedSet, Muscle
from src.domain.ports.exercise_repository import ExerciseRepository


class SqlAlchemyExerciseRepository(SqlAlchemyRepository[Exercise, ExerciseRow], ExerciseRepository):
    row_type = ExerciseRow
    not_found = "Exercise not found"
    conflicts: ClassVar = {"uq_exercises_owner_id_name": ExerciseExistsError}

    async def hold_own(self, owner_id: UUID, exercise_ids: Collection[UUID]) -> list[Exercise]:
        # Like `hold`.
        rows = await self._session.scalars(
            select(ExerciseRow)
            .where(ExerciseRow.owner_id == owner_id, ExerciseRow.id.in_(exercise_ids))
            .order_by(ExerciseRow.id)
            .with_for_update(read=True)
        )
        return [self._to_entity(row) for row in rows]

    async def of_owner(self, owner_id: UUID) -> list[Exercise]:
        rows = await self._session.scalars(
            select(ExerciseRow).where(ExerciseRow.owner_id == owner_id)
        )
        return [self._to_entity(row) for row in rows]

    async def lock_all(self, owner_id: UUID) -> list[Exercise]:
        found = await self._session.scalars(
            select(ExerciseRow)
            .where(ExerciseRow.owner_id == owner_id)
            .order_by(ExerciseRow.id)
            .with_for_update(key_share=True)
        )
        rows = found.all()
        self._locked.extend(rows)
        return [self._to_entity(row) for row in rows]

    async def summaries(self, owner_id: UUID) -> list[ExerciseSummary]:
        # A list never has the same name twice, so the order is always the same.
        rows = await self._session.scalars(
            select(ExerciseRow)
            .where(ExerciseRow.owner_id == owner_id, ExerciseRow.hidden.is_(False))
            .order_by(func.lower(ExerciseRow.name))
        )
        exercises = [self._to_entity(row) for row in rows]

        workouts = defaultdict[UUID, list[str]](list)
        for exercise_id, name in await self._session.execute(
            select(WorkoutExerciseRow.exercise_id, WorkoutRow.name)
            .join(WorkoutTaskRow, WorkoutTaskRow.id == WorkoutExerciseRow.task_id)
            .join(WorkoutRow, WorkoutRow.id == WorkoutTaskRow.workout_id)
            .where(WorkoutRow.owner_id == owner_id)
            .group_by(WorkoutExerciseRow.exercise_id, WorkoutRow.id)
            .order_by(WorkoutRow.created_at, WorkoutRow.id)
        ):
            workouts[exercise_id].append(name)

        done = {
            row.exercise_id: row
            for row in await self._session.execute(
                select(
                    WorkoutLogExerciseRow.exercise_id,
                    func.count(WorkoutLogRow.id.distinct()).label("times"),
                    func.max(WorkoutLogRow.done_on).label("last_on"),
                )
                .join(WorkoutLogRow, WorkoutLogRow.id == WorkoutLogExerciseRow.log_id)
                .where(WorkoutLogRow.owner_id == owner_id)
                .group_by(WorkoutLogExerciseRow.exercise_id)
            )
        }
        bests = {
            row.exercise_id: LoggedSet(row.reps, row.weight_kg)
            for row in await self._session.execute(
                select(
                    WorkoutLogExerciseRow.exercise_id,
                    WorkoutLogSetRow.weight_kg,
                    WorkoutLogSetRow.reps,
                )
                .ext(distinct_on(WorkoutLogExerciseRow.exercise_id))
                .join(WorkoutLogRow, WorkoutLogRow.id == WorkoutLogExerciseRow.log_id)
                .join(
                    WorkoutLogSetRow, WorkoutLogSetRow.log_exercise_id == WorkoutLogExerciseRow.id
                )
                .where(WorkoutLogRow.owner_id == owner_id)
                .order_by(
                    WorkoutLogExerciseRow.exercise_id,
                    WorkoutLogSetRow.weight_kg.desc().nulls_last(),
                    WorkoutLogSetRow.reps.desc(),
                )
            )
        }
        return [
            ExerciseSummary(
                exercise=each,
                workouts=tuple(workouts[each.id]),
                times_done=done[each.id].times if each.id in done else 0,
                last_done_on=done[each.id].last_on if each.id in done else None,
                best=bests.get(each.id),
            )
            for each in exercises
        ]

    async def named(
        self, owner_id: UUID, names: Collection[str]
    ) -> Mapping[str, Sequence[Exercise]]:
        # Only the database says which names are the same, like its unique index.
        asked = func.unnest(cast(list(names), ARRAY(String))).column_valued("asked")
        rows = await self._session.execute(
            select(asked, ExerciseRow)
            .where(
                ExerciseRow.owner_id == owner_id,
                func.lower(ExerciseRow.name) == func.lower(asked),
            )
            .order_by(ExerciseRow.hidden, ExerciseRow.updated_at.desc(), ExerciseRow.id)
        )
        found = defaultdict[str, list[Exercise]](list)
        for name, row in rows:
            found[name].append(self._to_entity(row))
        return found

    async def is_planned(self, exercise_id: UUID) -> bool:
        return await self._is_in(WorkoutExerciseRow, exercise_id)

    async def was_done(self, exercise_id: UUID) -> bool:
        return await self._is_in(WorkoutLogExerciseRow, exercise_id)

    async def _is_in(
        self, row_type: type[WorkoutExerciseRow | WorkoutLogExerciseRow], exercise_id: UUID
    ) -> bool:
        found = await self._session.scalar(
            select(exists().where(row_type.exercise_id == exercise_id))
        )
        return bool(found)

    async def replace(self, exercise_id: UUID, by: UUID) -> None:
        for row_type in (WorkoutExerciseRow, WorkoutLogExerciseRow):
            await self._session.execute(
                update(row_type)
                .where(row_type.exercise_id == exercise_id)
                .values(exercise_id=by)
                # Nothing here has read them.
                .execution_options(synchronize_session=False)
            )

    def _to_row(self, entity: Exercise) -> ExerciseRow:
        return ExerciseRow(
            id=entity.id,
            owner_id=entity.owner_id,
            name=entity.name,
            muscle=entity.muscle,
            hidden=entity.hidden,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    def _to_entity(self, row: ExerciseRow) -> Exercise:
        return Exercise(
            id=row.id,
            owner_id=row.owner_id,
            name=row.name,
            muscle=to_muscle(row.muscle),
            hidden=row.hidden,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


def to_muscle(value: str | None) -> Muscle | None:
    return None if value is None else Muscle(value)
