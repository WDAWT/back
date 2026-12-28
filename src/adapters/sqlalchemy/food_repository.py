from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import func, literal, or_, select

from src.adapters.sqlalchemy.models import FoodRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.food import Food, FoodUnit
from src.domain.model.nutrition import Nutrition
from src.domain.ports.food_repository import FoodRepository


class SqlAlchemyFoodRepository(SqlAlchemyRepository[Food, FoodRow], FoodRepository):
    row_type = FoodRow
    not_found = "Food not found"

    async def of_owner(self, owner_id: UUID) -> list[Food]:
        rows = await self._session.scalars(
            select(FoodRow)
            .where(FoodRow.owner_id == owner_id)
            .order_by(FoodRow.created_at, FoodRow.id)
        )
        return [self._to_entity(row) for row in rows]

    async def search(
        self, words: Sequence[Collection[str]], owner_id: UUID, limit: int
    ) -> list[Food]:
        # Reads the whole catalogue, in a few milliseconds: an index would not help such a small
        # table. The words are only made of letters and digits, without any wildcard.
        text = literal(" ").concat(FoodRow.search_text)
        first_word = or_(
            *(FoodRow.search_text.startswith(form) for form in words[0]),
            *(func.lower(FoodRow.name_en).startswith(form) for form in words[0]),
        )
        rows = await self._session.scalars(
            select(FoodRow)
            .where(
                or_(FoodRow.owner_id.is_(None), FoodRow.owner_id == owner_id),
                *(or_(*(text.contains(f" {form}") for form in forms)) for forms in words),
            )
            .order_by(
                FoodRow.owner_id.is_(None),
                func.coalesce(first_word, False).desc(),
                func.char_length(FoodRow.name),
                FoodRow.name,
                FoodRow.id,
            )
            .limit(limit)
        )
        return [self._to_entity(row) for row in rows]

    def _to_row(self, entity: Food) -> FoodRow:
        return FoodRow(
            id=entity.id,
            owner_id=entity.owner_id,
            ciqual_code=entity.ciqual_code,
            name=entity.name,
            name_en=entity.name_en,
            search_text=entity.search_text,
            unit=entity.unit,
            energy_kcal=entity.nutrition.energy_kcal,
            carbs=entity.nutrition.carbs,
            protein=entity.nutrition.protein,
            fat=entity.nutrition.fat,
            fiber=entity.nutrition.fiber,
            piece_weight=entity.piece_weight,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    def _to_entity(self, row: FoodRow) -> Food:
        return to_food(row)


def to_food(row: FoodRow) -> Food:
    return Food(
        id=row.id,
        owner_id=row.owner_id,
        ciqual_code=row.ciqual_code,
        name=row.name,
        name_en=row.name_en,
        unit=FoodUnit(row.unit),
        nutrition=Nutrition(
            energy_kcal=row.energy_kcal,
            carbs=row.carbs,
            protein=row.protein,
            fat=row.fat,
            fiber=row.fiber,
        ),
        piece_weight=row.piece_weight,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
