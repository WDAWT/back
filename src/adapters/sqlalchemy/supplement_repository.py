from uuid import UUID

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import joinedload

from src.adapters.sqlalchemy.models import DoseRow, SupplementRow, UserRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.nutrition import Nutrition
from src.domain.model.supplement import Dose, DoseUnit, Supplement
from src.domain.ports.supplement_repository import SupplementRepository


class SqlAlchemySupplementRepository(
    SqlAlchemyRepository[Supplement, SupplementRow], SupplementRepository
):
    row_type = SupplementRow
    not_found = "Supplement not found"

    async def get(self, supplement_id: UUID) -> Supplement | None:
        found = await self._read(SupplementRow.id == supplement_id)
        return found[0] if found else None

    async def of_owner(self, owner_id: UUID) -> list[Supplement]:
        return await self._read(SupplementRow.owner_id == owner_id)

    async def with_reminders(self) -> list[Supplement]:
        owners = select(UserRow.id).where(UserRow.restock_reminders_enabled)
        return await self._read(SupplementRow.owner_id.in_(owners))

    async def _read(self, condition: ColumnElement[bool]) -> list[Supplement]:
        # In a single query. With a second one for the doses, a change saved between the two would
        # give the old unit with the new dose. `lock` needs two: once it has the supplement, it
        # must see the doses as they are now, and nobody else can change them any more.
        rows = await self._session.scalars(
            select(SupplementRow)
            .options(joinedload(SupplementRow.doses, innerjoin=True))
            .where(condition)
            .order_by(SupplementRow.created_at, SupplementRow.id)
        )
        return [self._to_entity(row) for row in rows.unique()]

    def _to_row(self, entity: Supplement) -> SupplementRow:
        nutrition = entity.nutrition
        return SupplementRow(
            id=entity.id,
            owner_id=entity.owner_id,
            name=entity.name,
            description=entity.description,
            image_key=entity.image_key,
            purchase_url=entity.purchase_url,
            affiliate_code=entity.affiliate_code,
            strength=entity.strength,
            dose_unit=entity.dose_unit,
            timing=entity.timing,
            energy_kcal=nutrition and nutrition.energy_kcal,
            carbs=nutrition and nutrition.carbs,
            protein=nutrition and nutrition.protein,
            fat=nutrition and nutrition.fat,
            fiber=nutrition and nutrition.fiber,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            doses=[
                DoseRow(
                    supplement_id=entity.id,
                    starts_on=dose.starts_on,
                    dose_amount=dose.amount,
                    intakes_per_day=dose.intakes_per_day,
                    days_per_week=dose.days_per_week,
                )
                for dose in entity.doses
            ],
        )

    def _to_entity(self, row: SupplementRow) -> Supplement:
        return Supplement(
            id=row.id,
            owner_id=row.owner_id,
            name=row.name,
            description=row.description,
            image_key=row.image_key,
            purchase_url=row.purchase_url,
            affiliate_code=row.affiliate_code,
            strength=row.strength,
            dose_unit=DoseUnit(row.dose_unit),
            timing=row.timing,
            nutrition=nutrition_of(row),
            created_at=row.created_at,
            updated_at=row.updated_at,
            doses=tuple(
                Dose(
                    starts_on=dose.starts_on,
                    amount=dose.dose_amount,
                    intakes_per_day=dose.intakes_per_day,
                    days_per_week=dose.days_per_week,
                )
                for dose in row.doses
            ),
        )


def nutrition_of(row: SupplementRow) -> Nutrition | None:
    if row.energy_kcal is None or row.carbs is None or row.protein is None or row.fat is None:
        # A constraint of the table: all of them, or none.
        return None
    return Nutrition(
        energy_kcal=row.energy_kcal,
        carbs=row.carbs,
        protein=row.protein,
        fat=row.fat,
        fiber=row.fiber,
    )
