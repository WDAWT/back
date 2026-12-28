"""The charts of each member, and the numbers that they show. Only for them, whatever the role."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import InvalidInputError, NotFoundError
from src.domain.model.chart import MAX_CHARTS, Chart, ChartChanges, ChartSettings, Period
from src.domain.model.chart_data import ChartData, Drawing
from src.domain.model.exercise import Exercise
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.exercises import hold_own_exercises

# What the chart cannot do without: it is only checked when one of these changes. Otherwise a chart
# that lost its exercise could not even be renamed.
WHAT_IS_DRAWN = {"exercise_ids", "muscles", "indicators"}


@dataclass(frozen=True)
class DrawnChart:
    chart: Chart
    # In the order chosen by the owner, with their current names.
    exercises: tuple[Exercise, ...]
    data: ChartData


class ChartService:
    """Drawing all the charts of a page takes as many queries as drawing one."""

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def of_user(self, user: User, page_period: Period) -> list[DrawnChart]:
        """In the order of their owner. `page_period` is for those that have none of their own."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            return await self._draw(work, user, await work.charts.of_owner(user.id), page_period)

    async def preview(
        self, user: User, settings: ChartSettings, page_period: Period, week: date | None = None
    ) -> ChartData:
        """The numbers of a chart that is not saved, or of an earlier week."""
        settings = settings.cleaned()
        async with self._unit_of_work() as work:
            await work.snapshot()
            exercises = await _exercises_of(work, user)
            if not exercises.keys() >= set(settings.exercise_ids):
                raise InvalidInputError("An exercise does not exist, or belongs to someone else.")
            [data] = await self._draw_all(work, user, [settings], exercises, page_period, week)
        return data

    async def create(
        self, user: User, settings: ChartSettings, page_period: Period, *, name: str | None = None
    ) -> DrawnChart:
        """After the other charts of its owner."""
        now = self._clock.now()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started. Two new charts
            # cannot get the same position either.
            await work.users.lock(user.id)
            others = await work.charts.of_owner(user.id)
            chart = Chart(
                id=uuid4(),
                owner_id=user.id,
                position=max((each.position for each in others), default=0) + 1,
                name=name,
                settings=settings,
                created_at=now,
                updated_at=now,
            ).cleaned()
            chart.settings.check_choice()
            if len(others) >= MAX_CHARTS:
                raise InvalidInputError(f"You can have at most {MAX_CHARTS} charts.")
            await hold_own_exercises(work, user, chart.settings.exercise_ids)
            await work.charts.add(chart)
            [drawn] = await self._draw(work, user, [chart], page_period)
            await work.commit()
        return drawn

    async def update(
        self, user: User, chart_id: UUID, page_period: Period, **changes: Unpack[ChartChanges]
    ) -> DrawnChart:
        async with self._unit_of_work() as work:
            chart = await _lock_own(work, user, chart_id)
            settings: dict[str, Any] = {k: v for k, v in changes.items() if k != "name"}
            updated = replace(
                chart,
                name=changes.get("name", chart.name),
                settings=replace(chart.settings, **settings),
                updated_at=self._clock.now(),
            ).cleaned()
            if not WHAT_IS_DRAWN.isdisjoint(changes):
                updated.settings.check_choice()
            if "exercise_ids" in changes:
                await hold_own_exercises(work, user, updated.settings.exercise_ids)
            await work.charts.update(updated)
            [drawn] = await self._draw(work, user, [updated], page_period)
            await work.commit()
        return drawn

    async def reorder(
        self, user: User, chart_ids: Sequence[UUID], page_period: Period
    ) -> list[DrawnChart]:
        """All the charts of a user, in the order they want."""
        async with self._unit_of_work() as work:
            # No chart can be added meanwhile.
            await work.users.lock(user.id)
            charts = {chart.id: chart for chart in await work.charts.lock_all(user.id)}
            if len(chart_ids) != len(charts) or set(chart_ids) != set(charts):
                raise InvalidInputError("Send the identifier of each of your charts, once.")
            now = self._clock.now()
            ordered = []
            for position, chart_id in enumerate(chart_ids, start=1):
                chart = charts[chart_id]
                if chart.position != position:
                    chart = replace(chart, position=position, updated_at=now)
                    await work.charts.update(chart)
                ordered.append(chart)
            drawn = await self._draw(work, user, ordered, page_period)
            await work.commit()
        return drawn

    async def delete(self, user: User, chart_id: UUID) -> None:
        """What was lifted stays."""
        async with self._unit_of_work() as work:
            await _lock_own(work, user, chart_id)
            await work.charts.delete(chart_id)
            await work.commit()

    async def _draw(
        self, work: UnitOfWork, user: User, charts: Sequence[Chart], page_period: Period
    ) -> list[DrawnChart]:
        if not charts:
            return []
        exercises = await _exercises_of(work, user)
        settings = [chart.settings for chart in charts]
        drawn = await self._draw_all(work, user, settings, exercises, page_period)
        return [
            DrawnChart(chart, tuple(exercises[each] for each in chart.settings.exercise_ids), data)
            for chart, data in zip(charts, drawn, strict=True)
        ]

    async def _draw_all(
        self,
        work: UnitOfWork,
        user: User,
        charts: Sequence[ChartSettings],
        exercises: Mapping[UUID, Exercise],
        page_period: Period,
        week: date | None = None,
    ) -> list[ChartData]:
        traces, today = await work.workout_logs.traces(user.id), self._clock.today()
        drawings = [
            Drawing(settings, exercises, traces, today=today, page_period=page_period, week=week)
            for settings in charts
        ]
        since = min(drawing.needs_since for drawing in drawings)
        lifts = await work.workout_logs.lifts(user.id, since)
        return [drawing.draw(lifts) for drawing in drawings]


async def _exercises_of(work: UnitOfWork, user: User) -> dict[UUID, Exercise]:
    """Those that left the list included: what was done with them stays on the charts."""
    return {exercise.id: exercise for exercise in await work.exercises.of_owner(user.id)}


async def _lock_own(work: UnitOfWork, user: User, chart_id: UUID) -> Chart:
    # The owner first, like every use case that changes an exercise.
    await work.users.lock(user.id)
    # Before locking anything that belongs to someone else.
    chart = await work.charts.get(chart_id)
    if chart is None or chart.owner_id != user.id:
        raise NotFoundError("Chart not found")
    return await work.charts.lock(chart_id)
