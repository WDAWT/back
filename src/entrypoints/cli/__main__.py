"""Command line: `python -m src.entrypoints.cli --help`."""

import argparse
import asyncio
import logging
from collections.abc import Sequence

from src.config import Settings, load_settings
from src.container import build_image_storage

logger = logging.getLogger(__name__)


async def create_bucket(settings: Settings) -> None:
    await build_image_storage(settings).create_bucket()
    logger.info("The bucket %s is ready.", settings.s3_bucket)


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m src.entrypoints.cli")
    commands = parser.add_subparsers(metavar="command", required=True)
    command = commands.add_parser(
        "create-bucket",
        help="create the bucket of the images and let everyone read them (safe to run again)",
    )
    command.set_defaults(run=create_bucket)

    run = parser.parse_args(arguments).run
    settings = load_settings()
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    asyncio.run(run(settings))


if __name__ == "__main__":
    main()
