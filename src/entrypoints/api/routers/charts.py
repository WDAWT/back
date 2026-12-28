"""The charts of the progress page. Only for their owner, whatever the role."""

from datetime import date
from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from src.domain.model.chart import MAX_CHARTS, Period
from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import error
from src.entrypoints.api.schemas.chart import (
    ChartDataResponse,
    ChartResponse,
    ChartSettingsRequest,
    CreateChartRequest,
    EditChartRequest,
    ReorderChartsRequest,
)

UNKNOWN = error("not_found")
INVALID = error("nothing_to_draw", "invalid_input", "validation_error")
router = APIRouter(tags=["charts"], responses={401: error("invalid_access_token")})

PagePeriod = Annotated[
    Period, Query(description="That of the page, for the charts that have none of their own")
]


@router.get("/users/me/charts", summary="Read your own charts")
async def read_my_charts(
    user: CurrentUser, services: Services, period: PagePeriod = Period.TWELVE_WEEKS
) -> list[ChartResponse]:
    """In the order you chose, with everything to draw them: the page needs no other request."""
    return [ChartResponse.of(each) for each in await services.charts.of_user(user, period)]


@router.put(
    "/users/me/charts/order",
    summary="Reorder your charts",
    responses={422: error("invalid_input", "validation_error")},
)
async def reorder_charts(
    body: ReorderChartsRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
) -> list[ChartResponse]:
    drawn = await services.charts.reorder(user, body.chart_ids, period)
    return [ChartResponse.of(each) for each in drawn]


@router.post(
    "/users/me/charts/preview",
    summary="Draw a chart without saving it",
    responses={422: error("invalid_input", "validation_error")},
)
async def preview_chart(
    body: ChartSettingsRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
    week: Annotated[
        date | None,
        Query(description="Any day of the week to show, for a chart of the week. By default, this"),
    ] = None,
) -> ChartDataResponse:
    """While its owner sets it up, or to go back to an earlier week."""
    settings = body.to_settings()
    data = await services.charts.preview(user, settings, period, week)
    return ChartDataResponse.of(data, settings)


@router.post(
    "/charts",
    summary="Create a chart",
    status_code=HTTPStatus.CREATED,
    responses={422: INVALID},
    description=f"After your other charts. You can have at most {MAX_CHARTS} of them.",
)
async def create_chart(
    body: CreateChartRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
) -> ChartResponse:
    return ChartResponse.of(
        await services.charts.create(user, body.to_settings(), period, name=body.name)
    )


@router.patch(
    "/charts/{chart_id}",
    summary="Edit one of your charts",
    responses={404: UNKNOWN, 422: INVALID},
)
async def edit_chart(
    chart_id: UUID,
    body: EditChartRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
) -> ChartResponse:
    """Send only what changes. Each list is sent whole."""
    return ChartResponse.of(
        await services.charts.update(user, chart_id, period, **body.to_changes())
    )


@router.delete(
    "/charts/{chart_id}",
    summary="Delete one of your charts",
    status_code=HTTPStatus.NO_CONTENT,
    responses={404: UNKNOWN},
)
async def delete_chart(chart_id: UUID, user: CurrentUser, services: Services) -> None:
    """Your validated workouts do not change."""
    await services.charts.delete(user, chart_id)
