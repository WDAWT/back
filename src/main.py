"""ASGI entrypoint: `uvicorn src.main:app`."""

import logging

from src.config import load_settings
from src.container import build_container
from src.entrypoints.api.access_log import HideCalendarTokens
from src.entrypoints.api.app import create_app

settings = load_settings()
logging.basicConfig(
    level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s"
)
logging.getLogger("uvicorn.access").addFilter(HideCalendarTokens())

app = create_app(build_container(settings))
