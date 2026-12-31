"""The charts of the health page. Only for their owner, whatever the role and the sharing."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from src.domain.model.chart import MAX_CHARTS, Period
from src.entrypoints.api.deps import CurrentUser, PagePeriod, Services
from src.entrypoints.api.errors import error
from src.entrypoints.api.schemas.chart import ReorderChartsRequest
from src.entrypoints.api.schemas.health_chart import (
    CreateHealthChartRequest,
    EditHealthChartRequest,
    HealthChartDataResponse,
    HealthChartResponse,
    HealthChartSettingsRequest,
)

UNKNOWN = error("not_found")
INVALID = error("invalid_input", "validation_error")
router = APIRouter(tags=["health charts"], responses={401: error("invalid_access_token")})


@router.get("/users/me/health-charts", summary="Read your own health charts")
async def read_my_health_charts(
    user: CurrentUser, services: Services, period: PagePeriod = Period.TWELVE_WEEKS
) -> list[HealthChartResponse]:
    """In the order you chose, with everything to draw them: the page needs no other request."""
    drawn = await services.health_charts.of_user(user, period)
    return [HealthChartResponse.of(each) for each in drawn]


@router.put(
    "/users/me/health-charts/order",
    summary="Reorder your health charts",
    responses={422: INVALID},
)
async def reorder_health_charts(
    body: ReorderChartsRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
) -> list[HealthChartResponse]:
    drawn = await services.health_charts.reorder(user, body.chart_ids, period)
    return [HealthChartResponse.of(each) for each in drawn]


@router.post(
    "/users/me/health-charts/preview",
    summary="Draw a health chart without saving it",
    responses={422: INVALID},
)
async def preview_health_chart(
    body: HealthChartSettingsRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
) -> HealthChartDataResponse:
    """While its owner sets it up."""
    data = await services.health_charts.preview(user, body.to_settings(), period)
    return HealthChartDataResponse.of(data)


@router.post(
    "/health-charts",
    summary="Create a health chart",
    status_code=HTTPStatus.CREATED,
    responses={422: INVALID},
    description=f"After your other health charts. You can have at most {MAX_CHARTS} of them.",
)
async def create_health_chart(
    body: CreateHealthChartRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
) -> HealthChartResponse:
    return HealthChartResponse.of(
        await services.health_charts.create(user, body.to_settings(), period, name=body.name)
    )


@router.patch(
    "/health-charts/{chart_id}",
    summary="Edit one of your health charts",
    responses={404: UNKNOWN, 422: INVALID},
)
async def edit_health_chart(
    chart_id: UUID,
    body: EditHealthChartRequest,
    user: CurrentUser,
    services: Services,
    period: PagePeriod = Period.TWELVE_WEEKS,
) -> HealthChartResponse:
    """Send only what changes. The indicators and the colors are sent whole."""
    return HealthChartResponse.of(
        await services.health_charts.update(user, chart_id, period, **body.to_changes())
    )


@router.delete(
    "/health-charts/{chart_id}",
    summary="Delete one of your health charts",
    status_code=HTTPStatus.NO_CONTENT,
    responses={404: UNKNOWN},
)
async def delete_health_chart(chart_id: UUID, user: CurrentUser, services: Services) -> None:
    """Your health entries do not change."""
    await services.health_charts.delete(user, chart_id)
