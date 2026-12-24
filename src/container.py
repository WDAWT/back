"""The only place where dependencies are assembled."""

from dataclasses import dataclass

from src.config import Settings


@dataclass(frozen=True)
class Container:
    settings: Settings


def build_container(settings: Settings) -> Container:
    return Container(settings=settings)
