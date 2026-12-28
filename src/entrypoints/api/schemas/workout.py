from decimal import Decimal
from typing import Any, Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.exercise import Muscle
from src.domain.model.workout import (
    MAX_EXERCISES,
    MAX_REPS,
    MAX_REST_SECONDS,
    MAX_SETS,
    MAX_TASKS,
    PlannedExercise,
    PlannedSet,
    TrainingMethod,
    Workout,
    WorkoutTask,
)
from src.entrypoints.api.schemas.base import RequestBody

NAME = "1 to 100 characters"
DESCRIPTION = "At most 2000 characters"
TASKS = f"In the order to follow. From 1 to {MAX_TASKS}, each with its own method."
EXERCISES = f"One, or two for a bi-set or a superset, or from 2 to {MAX_EXERCISES} for a circuit"
EXERCISE_NAME = (
    f"{NAME}. Whatever its case, that of one of your exercises. Any other name adds an exercise to"
    " your list. That of one that you deleted brings it back with its history, unless `muscle` is"
    " another one"
)
MUSCLE = (
    "Given to the exercise when it has none, such as a new one. Ignored when the one in your list"
    " has a muscle. With another muscle than one that you deleted, the name adds a new exercise,"
    " without the former history"
)
SETS = (
    f"For a group, only one: it is done again at each round. Otherwise, at most {MAX_SETS}, and at"
    " least 2 for a top set, which comes first, and for a drop set"
)
WEIGHT = "`null` at bodyweight. Otherwise more than 0, with at most 3 decimals"
REPS = f"From 1 to {MAX_REPS}. The least of them, for a range"
REPS_MAX = f"For a range such as 8-12, its end: more than `reps`, and at most {MAX_REPS}"
SET_REST = f"After this set, from 0 to {MAX_REST_SECONDS}. Always `null` in a group"
ROUNDS = f"For a group only, where it is required: from 1 to {MAX_SETS}"
TASK_REST = (
    f"At the end of each round, from 0 to {MAX_REST_SECONDS}. For a group only, where it is"
    " required"
)


class SetRequest(RequestBody):
    weight_kg: Decimal | None = Field(default=None, description=WEIGHT)
    reps: int = Field(description=REPS)
    reps_max: int | None = Field(default=None, description=REPS_MAX)
    rest_seconds: int | None = Field(default=None, description=SET_REST)

    def to_set(self) -> PlannedSet:
        return PlannedSet(**self.model_dump())


class ExerciseRequest(RequestBody):
    name: str = Field(description=EXERCISE_NAME, examples=["Développé couché"])
    muscle: Muscle | None = Field(default=None, description=MUSCLE)
    sets: list[SetRequest] = Field(max_length=MAX_SETS, description=SETS)

    def to_exercise(self) -> PlannedExercise:
        sets = tuple(each.to_set() for each in self.sets)
        return PlannedExercise(name=self.name, muscle=self.muscle, sets=sets)


class TaskRequest(RequestBody):
    """A *group* is a `bi_set`, a `superset` or a `circuit`."""

    method: TrainingMethod
    rounds: int | None = Field(default=None, description=ROUNDS)
    rest_seconds: int | None = Field(default=None, description=TASK_REST)
    exercises: list[ExerciseRequest] = Field(max_length=MAX_EXERCISES, description=EXERCISES)

    def to_task(self) -> WorkoutTask:
        return WorkoutTask(
            method=self.method,
            rounds=self.rounds,
            rest_seconds=self.rest_seconds,
            exercises=tuple(each.to_exercise() for each in self.exercises),
        )


class CreateWorkoutRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Push",
                "tasks": [
                    {
                        "method": "top_set",
                        "exercises": [
                            {
                                "name": "Développé couché",
                                "muscle": "chest",
                                "sets": [
                                    {"weight_kg": 60, "reps": 5, "rest_seconds": 180},
                                    {"weight_kg": 50, "reps": 8, "reps_max": 12},
                                    {"weight_kg": 50, "reps": 8, "reps_max": 12},
                                ],
                            }
                        ],
                    },
                    {
                        "method": "superset",
                        "rounds": 3,
                        "rest_seconds": 90,
                        "exercises": [
                            {"name": "Curl", "sets": [{"weight_kg": 12.5, "reps": 12}]},
                            {"name": "Dips", "sets": [{"reps": 12}]},
                        ],
                    },
                ],
            }
        }
    )

    name: str = Field(description=NAME)
    description: str | None = Field(default=None, description=DESCRIPTION)
    tasks: list[TaskRequest] = Field(default=[], max_length=MAX_TASKS, description=TASKS)


class EditWorkoutRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"name": "Push, light"}})

    name: str | MISSING = Field(default=MISSING, description=NAME)
    description: str | MISSING | None = Field(default=MISSING, description=DESCRIPTION)
    tasks: list[TaskRequest] | MISSING = Field(
        default=MISSING, max_length=MAX_TASKS, description=f"Replaces the whole list. {TASKS}"
    )


def with_tasks(body: CreateWorkoutRequest | EditWorkoutRequest) -> dict[str, Any]:
    """What `model_dump` gives, with the tasks as the use cases expect them."""
    fields = body.model_dump()
    if body.tasks is not MISSING:
        fields["tasks"] = tuple(task.to_task() for task in body.tasks)
    return fields


class SetResponse(BaseModel):
    weight_kg: float | None = Field(description="`null` at bodyweight")
    reps: int = Field(description="The least of them, for a range")
    reps_max: int | None = Field(description="The end of the range. `null` for a single number")
    rest_seconds: int | None = Field(description="After this set. Always `null` in a group")


class PlannedExerciseResponse(BaseModel):
    exercise_id: UUID
    name: str
    muscle: Muscle | None = Field(description="`null` until the owner says it")
    sets: list[SetResponse] = Field(
        description="In order. For a group, only one: it is done again at each round"
    )


class TaskResponse(BaseModel):
    method: TrainingMethod
    rounds: int | None = Field(description="For a group only")
    rest_seconds: int | None = Field(description="At the end of each round, for a group only")
    exercises: list[PlannedExerciseResponse] = Field(description="In order")

    @classmethod
    def of(cls, task: WorkoutTask) -> Self:
        return cls(
            method=task.method,
            rounds=task.rounds,
            rest_seconds=task.rest_seconds,
            exercises=[
                PlannedExerciseResponse(
                    exercise_id=exercise.exercise_id,
                    name=exercise.name,
                    muscle=exercise.muscle,
                    sets=[
                        SetResponse(
                            weight_kg=None if each.weight_kg is None else float(each.weight_kg),
                            reps=each.reps,
                            reps_max=each.reps_max,
                            rest_seconds=each.rest_seconds,
                        )
                        for each in exercise.sets
                    ],
                )
                for exercise in task.exercises
            ],
        )


class WorkoutResponse(BaseModel):
    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    tasks: list[TaskResponse] = Field(description="In order")

    @classmethod
    def of(cls, workout: Workout) -> Self:
        return cls(
            id=workout.id,
            owner_id=workout.owner_id,
            name=workout.name,
            description=workout.description,
            tasks=[TaskResponse.of(task) for task in workout.tasks],
        )
