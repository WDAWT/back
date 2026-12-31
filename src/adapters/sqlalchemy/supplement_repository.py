from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, select, update
from sqlalchemy.orm import joinedload

from src.adapters.sqlalchemy.models import DoseRow, SupplementRow, UserRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.nutrition import Nutrition
from src.domain.model.supplement import Dose, DoseUnit, Supplement, Weekday, usual_weekdays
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

    async def mark_emailed(self, moments: Mapping[UUID, datetime | None]) -> None:
        # All at once and in the same order as by `hold`, so that two transactions never wait for
        # each other.
        await self._session.execute(
            select(SupplementRow.id)
            .where(SupplementRow.id.in_(moments))
            .order_by(SupplementRow.id)
            .with_for_update(key_share=True)
        )
        for moment in set(moments.values()):
            await self._session.execute(
                update(SupplementRow)
                .where(SupplementRow.id.in_([each for each in moments if moments[each] == moment]))
                .values(restock_emailed_at=moment)
            )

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
            default_image=entity.default_image,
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
            restock_emailed_at=entity.restock_emailed_at,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            doses=[
                DoseRow(
                    supplement_id=entity.id,
                    starts_on=dose.starts_on,
                    dose_amount=dose.amount,
                    intakes_per_day=dose.intakes_per_day,
                    weekdays=list(dose.weekdays),
                    days_per_week=len(dose.weekdays),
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
            default_image=row.default_image,
            purchase_url=row.purchase_url,
            affiliate_code=row.affiliate_code,
            strength=row.strength,
            dose_unit=DoseUnit(row.dose_unit),
            timing=row.timing,
            nutrition=nutrition_of(row),
            restock_emailed_at=row.restock_emailed_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
            doses=tuple(
                Dose(
                    starts_on=dose.starts_on,
                    amount=dose.dose_amount,
                    intakes_per_day=dose.intakes_per_day,
                    weekdays=_weekdays_of(dose),
                )
                for dose in row.doses
            ),
        )


def _weekdays_of(row: DoseRow) -> tuple[Weekday, ...]:
    """v0.7 only writes how many they are, and leaves what the column holds by default."""
    if len(row.weekdays) != row.days_per_week:
        return usual_weekdays(row.days_per_week)
    return tuple(Weekday(day) for day in row.weekdays)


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
