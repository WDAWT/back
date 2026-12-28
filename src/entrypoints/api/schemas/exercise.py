from datetime import date
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.exercise import Exercise, ExerciseSummary, LoggedSet, Muscle
from src.entrypoints.api.schemas.base import RequestBody

NAME = "1 to 100 characters. Your list has only one exercise with this name, whatever its case"
MUSCLE = "The main one, which the sets count for. `null` until you say it"
NO_MUSCLE = "`null` to say it later"


class CreateExerciseRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={"example": {"name": "Développé couché", "muscle": "chest"}}
    )

    name: str = Field(description=NAME)
    muscle: Muscle | None = Field(default=None, description=NO_MUSCLE)


class EditExerciseRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"muscle": "chest"}})

    name: str | MISSING = Field(default=MISSING, description=NAME)
    muscle: Muscle | MISSING | None = Field(default=MISSING, description=NO_MUSCLE)


class MergeExerciseRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"name": "Développé couché"}})

    name: str = Field(description="The one of your exercises that stays, whatever its case")


class MuscleOfExercise(RequestBody):
    exercise_id: UUID
    muscle: Muscle


class SetMusclesRequest(RequestBody):
    muscles: list[MuscleOfExercise] = Field(
        max_length=1000, description="Each one once. The others do not change"
    )


class LoggedSetResponse(BaseModel):
    weight_kg: float | None = Field(description="`null` at bodyweight")
    reps: int

    @classmethod
    def of(cls, each: LoggedSet) -> Self:
        weight = None if each.weight_kg is None else float(each.weight_kg)
        return cls(weight_kg=weight, reps=each.reps)


class ExerciseResponse(BaseModel):
    id: UUID
    name: str
    muscle: Muscle | None = Field(description=MUSCLE)

    @classmethod
    def of(cls, exercise: Exercise) -> Self:
        return cls(id=exercise.id, name=exercise.name, muscle=exercise.muscle)


class ExerciseSummaryResponse(ExerciseResponse):
    workouts: list[str] = Field(
        description="The names of your workouts that contain it, from the first created to the last"
    )
    times_done: int = Field(description="In how many validated workouts")
    last_done_on: date | None = Field(description="`null` if you never did it")
    best_set: LoggedSetResponse | None = Field(
        description="The heaviest set, then the one with the most repetitions, whatever the method"
    )

    @classmethod
    def of_summary(cls, summary: ExerciseSummary) -> Self:
        return cls(
            **ExerciseResponse.of(summary.exercise).model_dump(),
            workouts=list(summary.workouts),
            times_done=summary.times_done,
            last_done_on=summary.last_done_on,
            best_set=None if summary.best is None else LoggedSetResponse.of(summary.best),
        )
