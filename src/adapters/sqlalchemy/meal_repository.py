from uuid import UUID

from sqlalchemy import exists, select

from src.adapters.sqlalchemy.food_repository import to_food
from src.adapters.sqlalchemy.models import MealFoodRow, MealRow, MealSupplementRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.adapters.sqlalchemy.supplement_repository import nutrition_of
from src.domain.model.meal import Meal, MealFood, MealSupplement
from src.domain.model.supplement import DoseUnit
from src.domain.ports.meal_repository import MealRepository


class SqlAlchemyMealRepository(SqlAlchemyRepository[Meal, MealRow], MealRepository):
    row_type = MealRow
    not_found = "Meal not found"

    async def of_owner(self, owner_id: UUID) -> list[Meal]:
        rows = await self._session.scalars(
            select(MealRow)
            .where(MealRow.owner_id == owner_id)
            .order_by(MealRow.created_at, MealRow.id)
        )
        return [self._to_entity(row) for row in rows]

    async def use_food(self, food_id: UUID) -> bool:
        used = await self._session.execute(select(exists().where(MealFoodRow.food_id == food_id)))
        return used.scalar_one()

    async def use_supplement(self, supplement_id: UUID) -> bool:
        used = await self._session.execute(
            select(exists().where(MealSupplementRow.supplement_id == supplement_id))
        )
        return used.scalar_one()

    def _to_row(self, entity: Meal) -> MealRow:
        return MealRow(
            id=entity.id,
            owner_id=entity.owner_id,
            name=entity.name,
            description=entity.description,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            foods=[
                MealFoodRow(
                    meal_id=entity.id,
                    food_id=each.food.id,
                    position=position,
                    quantity=each.quantity,
                    pieces=each.pieces,
                )
                for position, each in enumerate(entity.foods, start=1)
            ],
            supplements=[
                MealSupplementRow(
                    meal_id=entity.id,
                    supplement_id=each.supplement_id,
                    position=position,
                    quantity=each.quantity,
                )
                for position, each in enumerate(entity.supplements, start=1)
            ],
        )

    def _to_entity(self, row: MealRow) -> Meal:
        return to_meal(row)


def to_meal(row: MealRow) -> Meal:
    return Meal(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        description=row.description,
        created_at=row.created_at,
        updated_at=row.updated_at,
        foods=tuple(MealFood(to_food(each.food), each.quantity, each.pieces) for each in row.foods),
        supplements=tuple(
            MealSupplement(
                supplement_id=each.supplement_id,
                name=each.supplement.name,
                image_key=each.supplement.image_key,
                default_image=each.supplement.default_image,
                dose_unit=DoseUnit(each.supplement.dose_unit),
                unit_nutrition=nutrition_of(each.supplement),
                quantity=each.quantity,
            )
            for each in row.supplements
        ),
    )
