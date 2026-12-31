from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import Select, select

from src.adapters.sqlalchemy.models import HealthChartRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.health_chart import HealthChart, HealthChartSettings
from src.domain.ports.health_chart_repository import HealthChartRepository

SETTINGS = TypeAdapter(HealthChartSettings)


class SqlAlchemyHealthChartRepository(
    SqlAlchemyRepository[HealthChart, HealthChartRow], HealthChartRepository
):
    row_type = HealthChartRow
    not_found = "Chart not found"

    async def lock_all(self, owner_id: UUID) -> list[HealthChart]:
        found = await self._session.scalars(_of_owner(owner_id).with_for_update(key_share=True))
        rows = found.all()
        self._locked.extend(rows)
        return [self._to_entity(row) for row in rows]

    async def of_owner(self, owner_id: UUID) -> list[HealthChart]:
        rows = await self._session.scalars(_of_owner(owner_id))
        return [self._to_entity(row) for row in rows]

    def _to_row(self, entity: HealthChart) -> HealthChartRow:
        return HealthChartRow(
            id=entity.id,
            owner_id=entity.owner_id,
            position=entity.position,
            name=entity.name,
            settings=SETTINGS.dump_python(entity.settings, mode="json"),
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    def _to_entity(self, row: HealthChartRow) -> HealthChart:
        return HealthChart(
            id=row.id,
            owner_id=row.owner_id,
            position=row.position,
            name=row.name,
            settings=SETTINGS.validate_python(row.settings),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


def _of_owner(owner_id: UUID) -> Select[HealthChartRow]:
    # The id only separates two charts that would have the same position, or were created together.
    order = HealthChartRow.position, HealthChartRow.created_at, HealthChartRow.id
    return select(HealthChartRow).where(HealthChartRow.owner_id == owner_id).order_by(*order)
