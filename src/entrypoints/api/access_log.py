"""Keeps the secret addresses of the calendars out of the logs."""

import logging
import re

# Everything but the end that the two files have, even in an address with a mistake.
_TOKEN = re.compile(r"(/calendars/)[^?]*?(?=(?:/event)?\.ics(?:\?|$)|\?|$)", re.IGNORECASE)


class HideCalendarTokens(logging.Filter):
    """For the logger of uvicorn, which writes the path of every request."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _TOKEN.sub(r"\1***", value) if isinstance(value, str) else value
                for value in record.args
            )
        return True
