"""The calendars, for whoever has their secret address: none of these routes asks to log in."""

from typing import Annotated

from fastapi import APIRouter, Path, Request, Response

from src.domain.model.restock_calendar import CalendarView
from src.entrypoints.api.deps import Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.icalendar import MEDIA_TYPE, write_calendar
from src.entrypoints.api.schemas.restock_email import SharedCalendarResponse

# Without the null character, which PostgreSQL refuses.
Token = Annotated[str, Path(pattern=r"^[^\x00]*$", description="The secret of the calendar")]
ERROR = {"model": ErrorResponse}
FILE = {"content": {MEDIA_TYPE: {}}, "description": "In the iCalendar format"}
router = APIRouter(prefix="/calendars", tags=["calendars"], responses={404: ERROR})
# Out of /api/v1: calendars keep these addresses for years, whatever becomes of the API.
files_router = APIRouter(
    prefix="/calendars",
    tags=["calendars"],
    responses={200: FILE, 404: ERROR, 422: ERROR},
    default_response_class=Response,
)


@router.get("/{token}", summary="Read what a calendar shows")
async def read_calendar(token: Token, services: Services) -> SharedCalendarResponse:
    """For the page where users add it to their own calendar. The e-mails lead there."""
    return SharedCalendarResponse.of(await services.restock_calendars.view(token))


@files_router.head("/{token}.ics", include_in_schema=False)
@files_router.get("/{token}.ics", summary="The address that a calendar reads by itself")
async def read_calendar_file(token: Token, request: Request, services: Services) -> Response:
    """To subscribe to in Apple Calendar or Outlook.

    Holds one event at most, which follows the purchases. Empty when the e-mails are off, or have
    nothing to say yet.
    """
    # Every browser sends this header, and no calendar does. Someone who only looks at the address
    # has not connected anything.
    is_browser = "Sec-Fetch-Mode" in request.headers
    calendars = services.restock_calendars
    view = await (calendars.view(token) if is_browser else calendars.read(token))
    return _file(view, "wdawt", services, alone=False)


@files_router.get("/{token}/event.ics", summary="Download the event alone")
async def download_event(token: Token, services: Services) -> Response:
    """For those who do not want to subscribe: it will not follow the purchases.

    Answers 404 without an event, like the calendar when it is empty.
    """
    view, event = await services.restock_calendars.download(token)
    return _file(view, f"wdawt-{event.day}", services, alone=True)


def _file(view: CalendarView, name: str, services: Services, *, alone: bool) -> Response:
    site_url, now = str(services.settings.site_url), services.clock.now()
    content = write_calendar(view, alone=alone, site_url=site_url, now=now)
    headers = {
        # Not "attachment": an iPhone then opens its calendar instead of saving a file. The other
        # browsers cannot show it, so they download it.
        "Content-Disposition": f'inline; filename="{name}.ics"',
        "Cache-Control": "private, no-cache",
    }
    return Response(content, media_type=MEDIA_TYPE, headers=headers)
