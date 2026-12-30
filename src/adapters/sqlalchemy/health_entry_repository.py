from collections.abc import Collection
from datetime import date
from typing import ClassVar
from uuid import UUID

from sqlalchemy import func, select

from src.adapters.sqlalchemy.models import HealthEntryRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.exceptions import HealthEntryExistsError
from src.domain.model.health_entry import HealthEntry, HealthPeriod
from src.domain.model.page import Page
from src.domain.ports.health_entry_repository import HealthEntryRepository


class SqlAlchemyHealthEntryRepository(
    SqlAlchemyRepository[HealthEntry, HealthEntryRow], HealthEntryRepository
):
    row_type = HealthEntryRow
    not_found = "Health entry not found"
    conflicts: ClassVar = {"uq_health_entries_owner_id_starts_on_period": HealthEntryExistsError}

    async def page(self, owner_id: UUID, limit: int, offset: int) -> Page[HealthEntry]:
        # A member has one entry for each period, so the order never changes between pages.
        rows = await self._session.scalars(
            select(HealthEntryRow)
            .where(HealthEntryRow.owner_id == owner_id)
            .order_by(HealthEntryRow.starts_on.desc(), HealthEntryRow.period.desc())
            .limit(limit)
            .offset(offset)
        )
        total = await self._session.execute(
            select(func.count())
            .select_from(HealthEntryRow)
            .where(HealthEntryRow.owner_id == owner_id)
        )
        return Page([self._to_entity(row) for row in rows], total.scalar_one())

    async def of_owner(self, owner_id: UUID) -> list[HealthEntry]:
        rows = await self._session.scalars(
            select(HealthEntryRow)
            .where(HealthEntryRow.owner_id == owner_id)
            .order_by(HealthEntryRow.starts_on, HealthEntryRow.period)
        )
        return [self._to_entity(row) for row in rows]

    async def starting_on(
        self, owner_id: UUID, period: HealthPeriod, days: Collection[date]
    ) -> list[HealthEntry]:
        rows = await self._session.scalars(
            select(HealthEntryRow).where(
                HealthEntryRow.owner_id == owner_id,
                HealthEntryRow.period == period,
                HealthEntryRow.starts_on.in_(days),
            )
        )
        return [self._to_entity(row) for row in rows]

    def _to_row(self, entity: HealthEntry) -> HealthEntryRow:
        return HealthEntryRow(
            id=entity.id,
            owner_id=entity.owner_id,
            period=entity.period,
            starts_on=entity.starts_on,
            weight_kg=entity.weight_kg,
            sleep_minutes=entity.sleep_minutes,
            sleep_quality=entity.sleep_quality,
            digestion_quality=entity.digestion_quality,
            stress_level=entity.stress_level,
            pain_level=entity.pain_level,
            fatigue_level=entity.fatigue_level,
            has_soreness=entity.has_soreness,
            soreness_areas=entity.soreness_areas,
            notes=entity.notes,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    def _to_entity(self, row: HealthEntryRow) -> HealthEntry:
        return HealthEntry(
            id=row.id,
            owner_id=row.owner_id,
            period=HealthPeriod(row.period),
            starts_on=row.starts_on,
            weight_kg=row.weight_kg,
            sleep_minutes=row.sleep_minutes,
            sleep_quality=row.sleep_quality,
            digestion_quality=row.digestion_quality,
            stress_level=row.stress_level,
            pain_level=row.pain_level,
            fatigue_level=row.fatigue_level,
            has_soreness=row.has_soreness,
            soreness_areas=row.soreness_areas,
            notes=row.notes,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
