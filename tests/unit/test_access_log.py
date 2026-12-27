"""The secret address of a calendar never reaches the logs of uvicorn."""

import importlib
import logging

import pytest
from uvicorn.logging import AccessFormatter

from src.entrypoints.api.access_log import HideCalendarTokens


@pytest.mark.parametrize(
    ("path", "written"),
    [
        ("/calendars/a-Secret_1.ics", "/calendars/***.ics"),
        ("/calendars/a-Secret_1/event.ics?x=1", "/calendars/***/event.ics?x=1"),
        ("/api/v1/calendars/a-Secret_1", "/api/v1/calendars/***"),
        ("/api/v1/supplements/1?limit=2", "/api/v1/supplements/1?limit=2"),
        # With a mistake, the address answers 404 but still holds the secret.
        ("/calendars//a-Secret_1.ics", "/calendars/***.ics"),
        ("/Calendars/.a-Secret_1.ics", "/Calendars/***.ics"),
        ("/calendars/a-Secret_1.ics/event", "/calendars/***"),
        ("/calendars/a-Secret_1/other?x=1", "/calendars/***?x=1"),
    ],
)
def test_the_token_is_hidden(path: str, written: str, env: pytest.MonkeyPatch) -> None:
    # What uvicorn starts, which installs the filter.
    main = importlib.import_module("src.main")
    # As uvicorn writes it.
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("10.0.0.1:5000", "GET", path, "1.1", 200),
        None,
    )

    assert main.app
    for each in logging.getLogger("uvicorn.access").filters:
        assert isinstance(each, HideCalendarTokens)
        assert each.filter(record)

    formatter = AccessFormatter('%(client_addr)s "%(request_line)s"', use_colors=False)
    assert formatter.format(record) == f'10.0.0.1:5000 "GET {written} HTTP/1.1"'
