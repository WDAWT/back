from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import Select, select

from src.adapters.sqlalchemy.models import ChartExerciseRow, ChartRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.chart import Chart, ChartSettings
from src.domain.ports.chart_repository import ChartRepository

SETTINGS = TypeAdapter(ChartSettings)


class SqlAlchemyChartRepository(SqlAlchemyRepository[Chart, ChartRow], ChartRepository):
    row_type = ChartRow
    not_found = "Chart not found"

    async def lock_all(self, owner_id: UUID) -> list[Chart]:
        found = await self._session.scalars(_of_owner(owner_id).with_for_update(key_share=True))
        rows = found.all()
        self._locked.extend(rows)
        return [self._to_entity(row) for row in rows]

    async def of_owner(self, owner_id: UUID) -> list[Chart]:
        rows = await self._session.scalars(_of_owner(owner_id))
        return [self._to_entity(row) for row in rows]

    def _to_row(self, entity: Chart) -> ChartRow:
        return ChartRow(
            id=entity.id,
            owner_id=entity.owner_id,
            position=entity.position,
            name=entity.name,
            # The exercises have their own table, which follows them when they are deleted.
            settings=SETTINGS.dump_python(entity.settings, mode="json", exclude={"exercise_ids"}),
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            exercises=[
                ChartExerciseRow(chart_id=entity.id, exercise_id=exercise_id, position=position)
                for position, exercise_id in enumerate(entity.settings.exercise_ids, start=1)
            ],
        )

    def _to_entity(self, row: ChartRow) -> Chart:
        exercise_ids = tuple(each.exercise_id for each in row.exercises)
        return Chart(
            id=row.id,
            owner_id=row.owner_id,
            position=row.position,
            name=row.name,
            settings=SETTINGS.validate_python(row.settings | {"exercise_ids": exercise_ids}),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


def _of_owner(owner_id: UUID) -> Select[ChartRow]:
    # The id only separates two charts that would have the same position, or were created together.
    order = ChartRow.position, ChartRow.created_at, ChartRow.id
    return select(ChartRow).where(ChartRow.owner_id == owner_id).order_by(*order)
