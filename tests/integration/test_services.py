"""The services of docker-compose.yml answer where the configuration says.

The tests of the database, through the API, come with lot 4.
"""

import asyncio
from urllib.parse import urlsplit

from src.config import Settings


async def test_the_database_listens(settings: Settings) -> None:
    url = urlsplit(settings.database_url.get_secret_value())

    _, writer = await asyncio.open_connection(url.hostname, url.port)

    writer.close()
    await writer.wait_closed()
