from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from itertools import groupby
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    ColumnElement,
    Row,
    Select,
    SQLColumnExpression,
    String,
    Uuid,
    and_,
    any_,
    case,
    func,
    literal,
    select,
    tuple_,
)
from sqlalchemy.dialects.postgresql import ARRAY, aggregate_order_by, distinct_on
from sqlalchemy.sql.elements import Over
from sqlalchemy.types import TypeEngine

from src.adapters.sqlalchemy.exercise_repository import to_muscle
from src.adapters.sqlalchemy.models import (
    WorkoutLogExerciseRow,
    WorkoutLogRow,
    WorkoutLogSetRow,
)
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.chart_data import Lift, Trace, Track
from src.domain.model.exercise import LoggedSet
from src.domain.model.page import Page
from src.domain.model.workout import TrainingMethod
from src.domain.model.workout_log import (
    Before,
    Best,
    LastTime,
    LiftMethod,
    LoggedExercise,
    LoggedTask,
    Performance,
    WorkoutLog,
)
from src.domain.ports.workout_log_repository import WorkoutLogRepository

# Of two workouts done on the same day, the one saved last comes last. The id only separates two
# that were saved at the same moment.
IN_TIME = (WorkoutLogRow.done_on, WorkoutLogRow.created_at, WorkoutLogRow.id)


class SqlAlchemyWorkoutLogRepository(
    SqlAlchemyRepository[WorkoutLog, WorkoutLogRow], WorkoutLogRepository
):
    row_type = WorkoutLogRow
    not_found = "Validated workout not found"

    async def page(
        self,
        owner_id: UUID,
        limit: int,
        offset: int,
        *,
        workout_id: UUID | None = None,
        workout_name: str | None = None,
    ) -> Page[WorkoutLog]:
        wanted = [WorkoutLogRow.owner_id == owner_id]
        if workout_id is not None:
            wanted.append(WorkoutLogRow.workout_id == workout_id)
        if workout_name is not None:
            wanted.append(WorkoutLogRow.workout_name == workout_name)
        rows = await self._session.scalars(
            select(WorkoutLogRow)
            .where(*wanted)
            .order_by(*(column.desc() for column in IN_TIME))
            .limit(limit)
            .offset(offset)
        )
        total = await self._session.execute(
            select(func.count()).select_from(WorkoutLogRow).where(*wanted)
        )
        return Page([self._to_entity(row) for row in rows], total.scalar_one())

    async def workout_names(self, owner_id: UUID) -> list[str]:
        names = await self._session.scalars(
            select(WorkoutLogRow.workout_name)
            .where(WorkoutLogRow.owner_id == owner_id)
            .group_by(WorkoutLogRow.workout_name)
            .order_by(func.lower(WorkoutLogRow.workout_name), WorkoutLogRow.workout_name)
        )
        return list(names)

    async def before(self, logs: Sequence[WorkoutLog]) -> Mapping[UUID, Before]:
        if not logs:
            return {}
        bests = defaultdict[UUID, dict[tuple[UUID, LiftMethod], Best]](dict)
        for row in await self._session.execute(_bests_before(logs)):
            # Neither the first time.
            if row.weight_kg is not None or row.reps is not None:
                best = Best(weight_kg=row.weight_kg, reps=row.reps)
                bests[row.log_id][row.exercise_id, LiftMethod(row.method)] = best

        found = (await self._session.execute(_last_times_before(logs))).all()
        last_times = defaultdict[UUID, dict[tuple[UUID, TrainingMethod], LastTime]](dict)
        for row, last in zip(found, await self._last_times(found), strict=True):
            last_times[row.log_id][row.exercise_id, TrainingMethod(row.method)] = last
        return {log.id: Before(bests[log.id], last_times[log.id]) for log in logs}

    async def last_times(
        self,
        exercises: Collection[tuple[UUID, TrainingMethod]],
        until: date,
        *,
        before: WorkoutLog | None = None,
    ) -> Mapping[tuple[UUID, TrainingMethod], LastTime]:
        earlier = WorkoutLogRow.done_on <= until
        if before is not None:
            place = until, before.created_at, before.id
            earlier = and_(tuple_(*IN_TIME) < place, WorkoutLogRow.id != before.id)
        # The last time of each exercise with each method: the one that is asked for can be missing.
        with_each_method = (
            select(
                WorkoutLogExerciseRow.exercise_id,
                WorkoutLogExerciseRow.method,
                WorkoutLogRow.id.label("last_id"),
                WorkoutLogRow.done_on.label("last_on"),
                WorkoutLogRow.created_at,
            )
            .join(WorkoutLogRow, WorkoutLogRow.id == WorkoutLogExerciseRow.log_id)
            .where(
                WorkoutLogExerciseRow.exercise_id
                == any_(_listed({exercise_id for exercise_id, _ in exercises})),
                earlier,
            )
            .ext(distinct_on(WorkoutLogExerciseRow.exercise_id, WorkoutLogExerciseRow.method))
            .order_by(
                WorkoutLogExerciseRow.exercise_id,
                WorkoutLogExerciseRow.method,
                *(column.desc() for column in IN_TIME),
            )
        )
        found = (await self._session.execute(with_each_method)).all()
        known: dict[tuple[UUID, TrainingMethod | None], Row[*tuple[Any, ...]]] = {}
        for row in sorted(
            found, key=lambda row: (row.last_on, row.created_at, row.last_id), reverse=True
        ):
            known[row.exercise_id, TrainingMethod(row.method)] = row
            # The newest one, when any method will do.
            known.setdefault((row.exercise_id, None), row)
        chosen = {
            (exercise_id, method): known.get((exercise_id, method), known[exercise_id, None])
            for exercise_id, method in exercises
            if (exercise_id, None) in known
        }
        return dict(zip(chosen, await self._last_times([*chosen.values()]), strict=True))

    async def _last_times(self, found: Sequence[Row[*tuple[Any, ...]]]) -> list[LastTime]:
        """What was done in each of these: the workout, its day, the exercise and the method."""
        keys = [(row.last_id, row.exercise_id, row.method) for row in found]
        wanted = (
            func.unnest(
                _listed([key[0] for key in keys]),
                _listed([key[1] for key in keys]),
                _listed([key[2] for key in keys], String),
            )
            .table_valued("log_id", "exercise_id", "method")
            .render_derived("wanted")
        )
        rows = await self._session.scalars(
            select(WorkoutLogExerciseRow)
            .where(
                tuple_(
                    WorkoutLogExerciseRow.log_id,
                    WorkoutLogExerciseRow.exercise_id,
                    WorkoutLogExerciseRow.method,
                ).in_(select(wanted.c.log_id, wanted.c.exercise_id, wanted.c.method))
            )
            .order_by(WorkoutLogExerciseRow.task_position, WorkoutLogExerciseRow.position)
        )
        sets = defaultdict[tuple[UUID, UUID, str], list[tuple[LoggedSet, ...]]](list)
        for row in rows:
            sets[row.log_id, row.exercise_id, row.method].append(_to_sets(row))
        return [
            LastTime(
                tuple(
                    Performance(row.last_on, TrainingMethod(row.method), each) for each in sets[key]
                )
            )
            for row, key in zip(found, keys, strict=True)
        ]

    async def traces(self, owner_id: UUID) -> list[Trace]:
        method = lift_method().label("method")
        rows = await self._session.execute(
            select(
                WorkoutLogExerciseRow.exercise_id,
                method,
                WorkoutLogRow.workout_name,
                func.min(WorkoutLogRow.done_on).label("first_on"),
                func.bool_and(WorkoutLogRow.workout_id.is_(None)).label("is_deleted"),
            )
            .join(WorkoutLogExerciseRow, WorkoutLogExerciseRow.log_id == WorkoutLogRow.id)
            .join(WorkoutLogSetRow, WorkoutLogSetRow.log_exercise_id == WorkoutLogExerciseRow.id)
            .where(WorkoutLogRow.owner_id == owner_id)
            .group_by(WorkoutLogExerciseRow.exercise_id, method, WorkoutLogRow.workout_name)
        )
        return [Trace(_to_track(row), row.first_on, row.is_deleted) for row in rows]

    async def lifts(self, owner_id: UUID, since: date) -> list[Lift]:
        rows = await self._session.execute(_lifts(owner_id, since))
        return [_to_lift(row) for row in rows]

    async def update(self, entity: WorkoutLog) -> None:
        # The one that `lock` read, so without another query.
        row = await self._session.get_one(WorkoutLogRow, entity.id)
        if self._to_entity(row).tasks != entity.tasks:
            # In two steps, because the new exercises take the positions of the former ones.
            row.exercises = []
            await self._write()
            row.exercises = _to_rows(entity)
        row.done_on = entity.done_on
        row.updated_at = entity.updated_at
        await self._write()

    def _to_row(self, entity: WorkoutLog) -> WorkoutLogRow:
        return WorkoutLogRow(
            id=entity.id,
            owner_id=entity.owner_id,
            workout_id=entity.workout_id,
            workout_name=entity.workout_name,
            done_on=entity.done_on,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            exercises=_to_rows(entity),
        )

    def _to_entity(self, row: WorkoutLogRow) -> WorkoutLog:
        tasks = [
            LoggedTask(TrainingMethod(exercises[0].method), tuple(map(_to_exercise, exercises)))
            for _, group in groupby(row.exercises, key=lambda each: each.task_position)
            if (exercises := list(group))
        ]
        return WorkoutLog(
            id=row.id,
            owner_id=row.owner_id,
            workout_id=row.workout_id,
            workout_name=row.workout_name,
            done_on=row.done_on,
            tasks=tuple(tasks),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


def _listed(values: Iterable[Any], each: type[TypeEngine[Any]] = Uuid) -> ColumnElement[list[Any]]:
    """In one parameter, whatever their number: PostgreSQL refuses thousands of them."""
    return literal([*values], ARRAY(each))


def _to_rows(log: WorkoutLog) -> list[WorkoutLogExerciseRow]:
    return [
        WorkoutLogExerciseRow(
            id=uuid4(),
            task_position=task_position,
            position=position,
            method=task.method,
            exercise_id=exercise.exercise_id,
            sets=[
                WorkoutLogSetRow(position=number, weight_kg=each.weight_kg, reps=each.reps)
                for number, each in enumerate(exercise.sets, start=1)
            ],
        )
        for task_position, task in enumerate(log.tasks, start=1)
        for position, exercise in enumerate(task.exercises, start=1)
    ]


def _to_exercise(row: WorkoutLogExerciseRow) -> LoggedExercise:
    return LoggedExercise(
        exercise_id=row.exercise_id,
        name=row.exercise.name,
        muscle=to_muscle(row.exercise.muscle),
        sets=_to_sets(row),
    )


def _to_sets(row: WorkoutLogExerciseRow) -> tuple[LoggedSet, ...]:
    return tuple(LoggedSet(each.reps, each.weight_kg) for each in row.sets)


def lift_method() -> ColumnElement[str]:
    """`LiftMethod.of`, for each set of a query."""
    is_back_off = and_(
        WorkoutLogExerciseRow.method == TrainingMethod.TOP_SET, WorkoutLogSetRow.position > 1
    )
    return case((is_back_off, LiftMethod.BACK_OFF), else_=WorkoutLogExerciseRow.method)


def _to_track(row: Row[*tuple[Any, ...]]) -> Track:
    return Track(row.exercise_id, LiftMethod(row.method), row.workout_name)


def _to_lift(row: Row[*tuple[Any, ...]]) -> Lift:
    lift = Lift(
        track=_to_track(row),
        log_id=row.log_id,
        done_on=row.done_on,
        set_count=row.set_count,
        reps=row.reps,
        longest=LoggedSet(row.longest_reps, row.longest_kg),
    )
    if not row.weighted_sets:
        return lift
    return replace(
        lift,
        heaviest=LoggedSet(row.heaviest_reps, row.heaviest_kg),
        strongest=LoggedSet(row.strongest_reps, row.strongest_kg),
        weighted_sets=row.weighted_sets,
        # The strength is 30 times too large.
        intensity=float(30 * row.total_kg / row.weighted_sets / row.strength),
    )


def _lifts(owner_id: UUID, since: date) -> Select[*tuple[Any, ...]]:
    method = lift_method().label("method")
    weight, reps = WorkoutLogSetRow.weight_kg, WorkoutLogSetRow.reps
    # `estimated_strength` 30 times, without any division: two equal sets stay equal.
    strength = weight * case((reps == 1, 30), else_=30 + reps)

    def first(column: SQLColumnExpression[Any], *order: ColumnElement[Any]) -> ColumnElement[Any]:
        best_first: ColumnElement[Any] = func.array_agg(aggregate_order_by(column, *order))
        return best_first[1]

    by_weight = weight.desc().nulls_last(), reps.desc()
    by_strength = strength.desc().nulls_last(), weight.desc()
    by_reps = reps.desc(), weight.desc().nulls_last()
    done = (
        select(WorkoutLogExerciseRow.exercise_id)
        .join(WorkoutLogRow, WorkoutLogRow.id == WorkoutLogExerciseRow.log_id)
        .join(WorkoutLogSetRow, WorkoutLogSetRow.log_exercise_id == WorkoutLogExerciseRow.id)
        .where(WorkoutLogRow.owner_id == owner_id)
    )
    # Everything else is only read from the first day that was asked for.
    earlier = (
        done.add_columns(func.max(strength).label("strength"))
        .where(WorkoutLogRow.done_on < since)
        .group_by(WorkoutLogExerciseRow.exercise_id)
        .subquery()
    )
    lifts = (
        done.add_columns(
            method,
            WorkoutLogRow.workout_name,
            WorkoutLogRow.id.label("log_id"),
            WorkoutLogRow.done_on,
            WorkoutLogRow.created_at,
            func.count().label("set_count"),
            func.sum(reps).label("reps"),
            first(weight, *by_weight).label("heaviest_kg"),
            first(reps, *by_weight).label("heaviest_reps"),
            first(weight, *by_strength).label("strongest_kg"),
            first(reps, *by_strength).label("strongest_reps"),
            first(weight, *by_reps).label("longest_kg"),
            first(reps, *by_reps).label("longest_reps"),
            func.count(weight).label("weighted_sets"),
            func.sum(weight).label("total_kg"),
            func.max(func.max(strength))
            .over(
                partition_by=WorkoutLogExerciseRow.exercise_id,
                order_by=WorkoutLogRow.done_on,
                range_=(None, 0),
            )
            .label("best"),
        )
        .where(WorkoutLogRow.done_on >= since)
        .group_by(WorkoutLogExerciseRow.exercise_id, method, WorkoutLogRow.id)
        .subquery()
    )
    return (
        # The best up to this day included, with any method: what the owner was worth then.
        select(lifts, func.greatest(lifts.c.best, earlier.c.strength).label("strength"))
        .outerjoin(earlier, earlier.c.exercise_id == lifts.c.exercise_id)
        .order_by(
            lifts.c.done_on, lifts.c.created_at, lifts.c.log_id, lifts.c.exercise_id, lifts.c.method
        )
    )


def _bests_before(logs: Sequence[WorkoutLog]) -> Select[*tuple[Any, ...]]:
    method = lift_method().label("method")
    in_each = (
        select(
            WorkoutLogRow.id.label("log_id"),
            WorkoutLogRow.done_on,
            WorkoutLogRow.created_at,
            WorkoutLogExerciseRow.exercise_id,
            method,
            func.max(WorkoutLogSetRow.weight_kg).label("weight_kg"),
            func.max(WorkoutLogSetRow.reps)
            .filter(WorkoutLogSetRow.weight_kg.is_(None))
            .label("reps"),
        )
        .join(WorkoutLogExerciseRow, WorkoutLogExerciseRow.log_id == WorkoutLogRow.id)
        .join(WorkoutLogSetRow, WorkoutLogSetRow.log_exercise_id == WorkoutLogExerciseRow.id)
        .where(*_up_to(logs))
        .group_by(WorkoutLogRow.id, WorkoutLogExerciseRow.exercise_id, method)
        .subquery()
    )

    def earlier(column: ColumnElement[Any]) -> Over[Any]:
        return func.max(column).over(
            partition_by=(in_each.c.exercise_id, in_each.c.method),
            order_by=(in_each.c.done_on, in_each.c.created_at, in_each.c.log_id),
            rows=(None, -1),
        )

    bests = select(
        in_each.c.log_id,
        in_each.c.exercise_id,
        in_each.c.method,
        earlier(in_each.c.weight_kg).label("weight_kg"),
        earlier(in_each.c.reps).label("reps"),
    ).subquery()
    return select(bests).where(bests.c.log_id.in_([log.id for log in logs]))


def _last_times_before(logs: Sequence[WorkoutLog]) -> Select[*tuple[Any, ...]]:
    in_each = (
        select(
            WorkoutLogRow.id.label("log_id"),
            WorkoutLogRow.done_on,
            WorkoutLogRow.created_at,
            WorkoutLogExerciseRow.exercise_id,
            WorkoutLogExerciseRow.method,
        )
        .distinct()
        .join(WorkoutLogExerciseRow, WorkoutLogExerciseRow.log_id == WorkoutLogRow.id)
        .where(*_up_to(logs))
        .subquery()
    )

    def last(column: ColumnElement[Any]) -> Over[Any]:
        return func.lag(column).over(
            partition_by=(in_each.c.exercise_id, in_each.c.method),
            order_by=(in_each.c.done_on, in_each.c.created_at, in_each.c.log_id),
        )

    last_times = select(
        in_each.c.log_id,
        in_each.c.exercise_id,
        in_each.c.method,
        last(in_each.c.log_id).label("last_id"),
        last(in_each.c.done_on).label("last_on"),
    ).subquery()
    return select(last_times).where(
        last_times.c.log_id.in_([log.id for log in logs]), last_times.c.last_id.is_not(None)
    )


def _up_to(logs: Sequence[WorkoutLog]) -> list[ColumnElement[bool]]:
    """What a workout can be compared with. Those that follow the last one are never read."""
    exercises = {exercise.exercise_id for log in logs for _, exercise in log.exercises}
    return [
        WorkoutLogExerciseRow.exercise_id == any_(_listed(exercises)),
        WorkoutLogRow.done_on <= max(log.done_on for log in logs),
    ]
