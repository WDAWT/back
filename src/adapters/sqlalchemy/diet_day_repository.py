from uuid import UUID

from sqlalchemy import func, select

from src.adapters.sqlalchemy.meal_repository import to_meal
from src.adapters.sqlalchemy.models import DietDayMealRow, DietDayRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.adapters.sqlalchemy.workout_repository import to_workout
from src.domain.model.diet_day import DayKind, DayMeal, DayWorkout, DietDay, in_order
from src.domain.ports.diet_day_repository import DietDayRepository

# The id only separates two days that would have the same position, or were created together.
OWN_ORDER = (DietDayRow.position, DietDayRow.created_at, DietDayRow.id)


class SqlAlchemyDietDayRepository(SqlAlchemyRepository[DietDay, DietDayRow], DietDayRepository):
    row_type = DietDayRow
    not_found = "Diet day not found"

    async def lock_all(self, owner_id: UUID) -> list[DietDay]:
        found = await self._session.scalars(
            select(DietDayRow)
            .where(DietDayRow.owner_id == owner_id)
            .order_by(*OWN_ORDER)
            .with_for_update(key_share=True)
        )
        rows = found.all()
        self._locked.extend(rows)
        return [self._to_entity(row) for row in rows]

    async def of_owner(self, owner_id: UUID) -> list[DietDay]:
        rows = await self._session.scalars(
            select(DietDayRow).where(DietDayRow.owner_id == owner_id).order_by(*OWN_ORDER)
        )
        return [self._to_entity(row) for row in rows]

    async def last_position(self, owner_id: UUID) -> int:
        last = await self._session.scalar(
            select(func.max(DietDayRow.position)).where(DietDayRow.owner_id == owner_id)
        )
        return last or 0

    async def latest(self, limit: int, exclude_owner_id: UUID | None) -> list[DietDay]:
        latest = select(DietDayRow).order_by(DietDayRow.created_at.desc(), DietDayRow.id)
        if exclude_owner_id is not None:
            latest = latest.where(DietDayRow.owner_id != exclude_owner_id)
        rows = await self._session.scalars(latest.limit(limit))
        return [self._to_entity(row) for row in rows]

    def _to_row(self, entity: DietDay) -> DietDayRow:
        planned = entity.workout
        return DietDayRow(
            id=entity.id,
            owner_id=entity.owner_id,
            name=entity.name,
            description=entity.description,
            position=entity.position,
            kind=entity.kind,
            workout_id=None if planned is None or planned.workout is None else planned.workout.id,
            workout_time=None if planned is None else planned.time,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            meals=[
                DietDayMealRow(diet_day_id=entity.id, meal_time=each.time, meal_id=each.meal.id)
                for each in entity.meals
            ],
        )

    def _to_entity(self, row: DietDayRow) -> DietDay:
        return DietDay(
            id=row.id,
            owner_id=row.owner_id,
            name=row.name,
            description=row.description,
            position=row.position,
            kind=DayKind(row.kind),
            workout=None
            if row.workout_time is None
            else DayWorkout(
                row.workout_time, None if row.workout is None else to_workout(row.workout)
            ),
            created_at=row.created_at,
            updated_at=row.updated_at,
            meals=in_order([DayMeal(each.meal_time, to_meal(each.meal)) for each in row.meals]),
        )
