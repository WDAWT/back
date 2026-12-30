"""The charts of how each member feels, and the numbers that they show.

Only for them, whatever the role and even when they share their health entries.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import InvalidInputError, NotFoundError
from src.domain.model.chart import MAX_CHARTS, Period
from src.domain.model.health_chart import (
    HealthChart,
    HealthChartChanges,
    HealthChartData,
    HealthChartSettings,
    HealthHistory,
)
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


@dataclass(frozen=True, repr=False)
class DrawnHealthChart:
    chart: HealthChart
    data: HealthChartData


class HealthChartService:
    """Drawing all the charts of a page takes as many queries as drawing one."""

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def of_user(self, user: User, page_period: Period) -> list[DrawnHealthChart]:
        """In the order of their owner. `page_period` is for those that have none of their own."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            charts = await work.health_charts.of_owner(user.id)
            return await self._draw(work, user, charts, page_period)

    async def preview(
        self, user: User, settings: HealthChartSettings, page_period: Period
    ) -> HealthChartData:
        """The numbers of a chart that is not saved."""
        settings = settings.cleaned()
        async with self._unit_of_work() as work:
            history = HealthHistory(await work.health_entries.of_owner(user.id))
        return history.draw(settings, today=self._clock.today(), page_period=page_period)

    async def create(
        self,
        user: User,
        settings: HealthChartSettings,
        page_period: Period,
        *,
        name: str | None = None,
    ) -> DrawnHealthChart:
        """After the other charts of its owner."""
        now = self._clock.now()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started. Two new charts
            # cannot get the same position either.
            await work.users.lock(user.id)
            others = await work.health_charts.of_owner(user.id)
            chart = HealthChart(
                id=uuid4(),
                owner_id=user.id,
                position=max((each.position for each in others), default=0) + 1,
                name=name,
                settings=settings,
                created_at=now,
                updated_at=now,
            ).cleaned()
            if len(others) >= MAX_CHARTS:
                raise InvalidInputError(f"You can have at most {MAX_CHARTS} health charts.")
            await work.health_charts.add(chart)
            [drawn] = await self._draw(work, user, [chart], page_period)
            await work.commit()
        return drawn

    async def update(
        self, user: User, chart_id: UUID, page_period: Period, **changes: Unpack[HealthChartChanges]
    ) -> DrawnHealthChart:
        async with self._unit_of_work() as work:
            chart = await _lock_own(work, user, chart_id)
            settings: dict[str, Any] = {k: v for k, v in changes.items() if k != "name"}
            updated = replace(
                chart,
                name=changes.get("name", chart.name),
                settings=replace(chart.settings, **settings),
                updated_at=self._clock.now(),
            ).cleaned()
            await work.health_charts.update(updated)
            [drawn] = await self._draw(work, user, [updated], page_period)
            await work.commit()
        return drawn

    async def reorder(
        self, user: User, chart_ids: Sequence[UUID], page_period: Period
    ) -> list[DrawnHealthChart]:
        """All the health charts of a user, in the order they want."""
        async with self._unit_of_work() as work:
            # No chart can be added meanwhile.
            await work.users.lock(user.id)
            charts = {chart.id: chart for chart in await work.health_charts.lock_all(user.id)}
            if len(chart_ids) != len(charts) or set(chart_ids) != set(charts):
                raise InvalidInputError("Send the identifier of each of your charts, once.")
            now = self._clock.now()
            ordered = []
            for position, chart_id in enumerate(chart_ids, start=1):
                chart = charts[chart_id]
                if chart.position != position:
                    chart = replace(chart, position=position, updated_at=now)
                    await work.health_charts.update(chart)
                ordered.append(chart)
            drawn = await self._draw(work, user, ordered, page_period)
            await work.commit()
        return drawn

    async def delete(self, user: User, chart_id: UUID) -> None:
        """The health entries stay."""
        async with self._unit_of_work() as work:
            await _lock_own(work, user, chart_id)
            await work.health_charts.delete(chart_id)
            await work.commit()

    async def _draw(
        self, work: UnitOfWork, user: User, charts: Sequence[HealthChart], page_period: Period
    ) -> list[DrawnHealthChart]:
        if not charts:
            return []
        history = HealthHistory(await work.health_entries.of_owner(user.id))
        today = self._clock.today()
        return [
            DrawnHealthChart(
                chart, history.draw(chart.settings, today=today, page_period=page_period)
            )
            for chart in charts
        ]


async def _lock_own(work: UnitOfWork, user: User, chart_id: UUID) -> HealthChart:
    # The owner first, like every use case that changes several charts.
    await work.users.lock(user.id)
    # Before locking anything that belongs to someone else.
    chart = await work.health_charts.get(chart_id)
    if chart is None or chart.owner_id != user.id:
        raise NotFoundError("Chart not found")
    return await work.health_charts.lock(chart_id)
