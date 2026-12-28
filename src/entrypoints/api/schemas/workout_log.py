from datetime import date
from decimal import Decimal
from typing import Any, Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.exercise import LoggedSet, Muscle
from src.domain.model.page import Page
from src.domain.model.workout import (
    MAX_EXERCISES,
    MAX_REPS,
    MAX_SETS,
    MAX_TASKS,
    TrainingMethod,
    Workout,
)
from src.domain.model.workout_log import (
    LiftMethod,
    LoggedExercise,
    LoggedTask,
    Performance,
    Record,
    ReviewedLog,
    WorkoutLog,
)
from src.entrypoints.api.schemas.base import RequestBody
from src.entrypoints.api.schemas.exercise import LoggedSetResponse

DONE_ON = "From January 1, 2000 to today. Several workouts can have the same day"
TASKS = f"In the order of the workout, without what was skipped. From 1 to {MAX_TASKS}"
EXERCISES = (
    f"One, or up to two for a bi-set or a superset and {MAX_EXERCISES} for a circuit, without what"
    " was skipped"
)
SETS = (
    f"Each one that was done, from 1 to {MAX_SETS}. For a group, one for each round. For a top set,"
    " the first one is the top set and the others are the back-off sets"
)
WEIGHT = "`null` at bodyweight. Otherwise more than 0, with at most 3 decimals"


class LoggedSetRequest(RequestBody):
    weight_kg: Decimal | None = Field(default=None, description=WEIGHT)
    reps: int = Field(description=f"What was really done, from 1 to {MAX_REPS}: never a range")


class LoggedExerciseRequest(RequestBody):
    exercise_id: UUID = Field(description="One of your exercises")
    sets: list[LoggedSetRequest] = Field(max_length=MAX_SETS, description=SETS)

    def to_exercise(self) -> LoggedExercise:
        sets = tuple(LoggedSet(**each.model_dump()) for each in self.sets)
        return LoggedExercise(self.exercise_id, sets)


class LoggedTaskRequest(RequestBody):
    method: TrainingMethod
    exercises: list[LoggedExerciseRequest] = Field(max_length=MAX_EXERCISES, description=EXERCISES)

    def to_task(self) -> LoggedTask:
        return LoggedTask(self.method, tuple(each.to_exercise() for each in self.exercises))


class ValidateWorkoutRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "done_on": "2026-12-28",
                "tasks": [
                    {
                        "method": "top_set",
                        "exercises": [
                            {
                                "exercise_id": "6f1c1c0e-6f5e-4f43-9d0a-2f6f2a1f7f10",
                                "sets": [
                                    {"weight_kg": 62.5, "reps": 5},
                                    {"weight_kg": 50, "reps": 9},
                                    {"weight_kg": 50, "reps": 8},
                                ],
                            }
                        ],
                    }
                ],
            }
        }
    )

    done_on: date = Field(description=DONE_ON)
    tasks: list[LoggedTaskRequest] = Field(max_length=MAX_TASKS, description=TASKS)


class EditWorkoutLogRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"done_on": "2026-12-27"}})

    done_on: date | MISSING = Field(default=MISSING, description=DONE_ON)
    tasks: list[LoggedTaskRequest] | MISSING = Field(
        default=MISSING, max_length=MAX_TASKS, description=f"Replaces the whole list. {TASKS}"
    )


def with_logged_tasks(body: ValidateWorkoutRequest | EditWorkoutLogRequest) -> dict[str, Any]:
    """What `model_dump` gives, with the tasks as the use cases expect them."""
    fields = body.model_dump()
    if body.tasks is not MISSING:
        fields["tasks"] = tuple(task.to_task() for task in body.tasks)
    return fields


class PerformanceResponse(BaseModel):
    done_on: date
    method: TrainingMethod
    sets: list[LoggedSetResponse] = Field(description="In order")

    @classmethod
    def of(cls, performance: Performance) -> Self:
        return cls(
            done_on=performance.done_on,
            method=performance.method,
            sets=[LoggedSetResponse.of(each) for each in performance.sets],
        )


class MuscleSets(BaseModel):
    muscle: Muscle
    sets: int


class RecordResponse(LoggedSetResponse):
    exercise_id: UUID
    name: str
    method: LiftMethod = Field(description="The top set and its back-off sets have their own ones")

    @classmethod
    def of_record(cls, record: Record) -> Self:
        return cls(
            **LoggedSetResponse.of(record.best).model_dump(),
            exercise_id=record.exercise_id,
            name=record.name,
            method=record.method,
        )


class DoneSetResponse(LoggedSetResponse):
    is_record: bool


class DoneExerciseResponse(BaseModel):
    exercise_id: UUID
    name: str = Field(description="What you call it now")
    muscle: Muscle | None
    sets: list[DoneSetResponse] = Field(description="In order")
    previous: PerformanceResponse | None = Field(
        description="The last time before this workout, with the same method. `null` if there is"
        " none"
    )


class DoneTaskResponse(BaseModel):
    method: TrainingMethod
    exercises: list[DoneExerciseResponse] = Field(description="In order")


class WorkoutLogResponse(BaseModel):
    id: UUID
    workout_id: UUID | None = Field(description="`null` once you have deleted the workout")
    workout_name: str = Field(description="That of the workout when you validated it")
    done_on: date
    set_count: int
    muscles: list[MuscleSets] = Field(
        description="The number of sets of each muscle, from the most to the least. The exercises"
        " without a muscle are left out"
    )
    improved_exercises: int = Field(
        description="How many had a better best set than the last time with the same method"
    )
    records: list[RecordResponse] = Field(
        description="The sets that beat everything you had done before with the same exercise and"
        " the same method: heavier or, if you never used any weight, longer. In the order of the"
        " workout"
    )
    tasks: list[DoneTaskResponse] = Field(description="In order")

    @classmethod
    def of(cls, reviewed: ReviewedLog) -> Self:
        log, records = reviewed.log, reviewed.records
        places = {record.place for record in records}
        previous = iter(reviewed.previous)
        return cls(
            id=log.id,
            workout_id=log.workout_id,
            workout_name=log.workout_name,
            done_on=log.done_on,
            set_count=reviewed.set_count,
            muscles=[MuscleSets(muscle=m, sets=sets) for m, sets in reviewed.sets_by_muscle],
            improved_exercises=reviewed.improved,
            records=[RecordResponse.of_record(record) for record in records],
            tasks=[
                DoneTaskResponse(
                    method=task.method,
                    exercises=[
                        DoneExerciseResponse(
                            exercise_id=exercise.exercise_id,
                            name=exercise.name,
                            muscle=exercise.muscle,
                            sets=[
                                DoneSetResponse(
                                    **LoggedSetResponse.of(each).model_dump(),
                                    is_record=(i, j, k) in places,
                                )
                                for k, each in enumerate(exercise.sets)
                            ],
                            previous=_performance(next(previous)),
                        )
                        for j, exercise in enumerate(task.exercises)
                    ],
                )
                for i, task in enumerate(log.tasks)
            ],
        )


class WorkoutLogsPage(BaseModel):
    items: list[WorkoutLogResponse]
    total: int = Field(
        description="Number of validated workouts, all pages included. With a filter, only those"
        " that match"
    )
    workout_names: list[str] = Field(
        description="Of all your validated workouts, whatever the filter, in alphabetical order"
    )

    @classmethod
    def of(cls, page: Page[ReviewedLog], names: list[str]) -> Self:
        items = [WorkoutLogResponse.of(each) for each in page.items]
        return cls(items=items, total=page.total, workout_names=names)


class LastExerciseResponse(BaseModel):
    exercise_id: UUID
    name: str
    last: PerformanceResponse | None = Field(
        description="With the method of the task or, if you never did it this way, with another"
        " one. `null` the first time"
    )


class LastTaskResponse(BaseModel):
    method: TrainingMethod
    exercises: list[LastExerciseResponse]


class LastPerformancesResponse(BaseModel):
    tasks: list[LastTaskResponse] = Field(description="Those of the workout, in the same order")

    @classmethod
    def of(cls, workout: Workout | WorkoutLog, performances: list[Performance | None]) -> Self:
        last = iter(performances)
        return cls(
            tasks=[
                LastTaskResponse(
                    method=task.method,
                    exercises=[
                        LastExerciseResponse(
                            exercise_id=exercise.exercise_id,
                            name=exercise.name,
                            last=_performance(next(last)),
                        )
                        for exercise in task.exercises
                    ],
                )
                for task in workout.tasks
            ]
        )


def _performance(performance: Performance | None) -> PerformanceResponse | None:
    return None if performance is None else PerformanceResponse.of(performance)
