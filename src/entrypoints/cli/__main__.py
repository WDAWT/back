"""Command line: `python -m src.entrypoints.cli --help`."""

import argparse
import asyncio
import logging
from collections.abc import Sequence
from getpass import getpass

from src.config import Settings, load_settings
from src.container import build_container, build_image_storage
from src.domain.exceptions import DomainError
from src.domain.model.user import User

logger = logging.getLogger(__name__)


def create_bucket(settings: Settings, _: argparse.Namespace) -> None:
    asyncio.run(build_image_storage(settings).create_bucket())
    logger.info("The bucket %s is ready.", settings.s3_bucket)


def create_admin(settings: Settings, options: argparse.Namespace) -> None:
    # Asked here rather than in an option, which would stay in the history of the terminal.
    password = getpass("Password, at least 8 characters: ")
    if getpass("The same password again: ") != password:
        raise SystemExit("The two passwords are different.")

    async def create() -> User:
        container = build_container(settings)
        try:
            return await container.auth.create_admin(options.email, options.username, password)
        finally:
            await container.database.close()

    try:
        user = asyncio.run(create())
    except DomainError as error:
        raise SystemExit(error.message) from None
    logger.info("%s is an admin and can log in.", user.username)


def create_password_link(settings: Settings, options: argparse.Namespace) -> None:
    async def create() -> str:
        container = build_container(settings)
        try:
            return await container.email_links.create_password_link(options.username)
        finally:
            await container.database.close()

    try:
        link = asyncio.run(create())
    except DomainError as error:
        raise SystemExit(error.message) from None
    logger.info("Works once, for one hour. Give it to %s only:", options.username)
    # Not in the logs, which are kept: only on the screen.
    print(link)  # noqa: T201


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m src.entrypoints.cli")
    commands = parser.add_subparsers(metavar="command", required=True)
    command = commands.add_parser(
        "create-bucket",
        help="create the bucket of the images and let everyone read them (safe to run again)",
    )
    command.set_defaults(run=create_bucket)
    command = commands.add_parser(
        "create-admin", help="create an account with the admin role, and ask for its password"
    )
    command.add_argument("--email", required=True)
    command.add_argument("--username", required=True)
    command.set_defaults(run=create_admin)

    command = commands.add_parser(
        "create-password-link",
        help="print a link to choose a new password, for a user who cannot receive the e-mail",
    )
    command.add_argument("--username", required=True)
    command.set_defaults(run=create_password_link)

    options = parser.parse_args(arguments)
    settings = load_settings()
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    options.run(settings, options)


if __name__ == "__main__":
    main()
