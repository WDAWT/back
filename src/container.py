"""The only place where dependencies are assembled."""

from dataclasses import dataclass

from src.adapters.sqlalchemy.database import Database
from src.config import Settings


@dataclass(frozen=True)
class Container:
    settings: Settings
    database: Database


def build_container(settings: Settings) -> Container:
    """Opens no connection: the API starts even when its services are not ready."""
    return Container(
        settings=settings,
        database=Database(settings.database_url.get_secret_value()),
    )
