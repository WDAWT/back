import asyncio
import io
import re
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import boto3
import httpx
from alembic.config import Config
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import NullPool, event, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.util import await_only

from src.adapters.system_clock import SystemClock
from src.config import Settings
from src.container import Container
from src.entrypoints.api.app import create_app

type Headers = dict[str, str]

PASSWORD = "a long password"
# What a supplement cannot do without. It makes four capsules a day.
MAGNESIUM = {"name": "Magnesium", "dose_amount": 2, "dose_unit": "capsule", "intakes_per_day": 2}
SKYR = {
    "name": "Skyr nature",
    "unit": "gram",
    "nutrition": {"energy_kcal": 62, "carbs": 4, "protein": 11, "fiber": None, "fat": 0.2},
    "piece_weight": None,
}
# The names of the catalogue, and the amounts of the example the maintainer approved.
RICE = "Riz blanc, cuit, sans sel ajouté"
CHICKEN = "Poulet, filet sans peau grillé/poêlé, bio"
GREEN_BEANS = "Haricot vert, cuit"


def api_client(container: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(container))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def register(client: httpx.AsyncClient, username: str = "Alice") -> dict[str, str]:
    """Creates an account and returns its tokens."""
    account = {"email": f"{username}@example.com", "username": username, "password": PASSWORD}
    response = await client.post("/api/v1/auth/register", json=account)
    assert response.status_code == 201, response.text
    tokens: dict[str, str] = response.json()
    return tokens


def bearer(tokens: dict[str, str]) -> Headers:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def add_supplement(
    client: httpx.AsyncClient, owner: Headers, **fields: object
) -> dict[str, Any]:
    response = await client.post("/api/v1/supplements", json=MAGNESIUM | fields, headers=owner)
    assert response.status_code == 201, response.text
    supplement: dict[str, Any] = response.json()
    return supplement


async def find_food(client: httpx.AsyncClient, user: Headers, name: str) -> dict[str, Any]:
    """The food of the catalogue that has exactly this name."""
    params: dict[str, str | int] = {"search": name, "limit": 100}
    response = await client.get("/api/v1/foods", params=params, headers=user)
    assert response.status_code == 200, response.text
    [food] = [food for food in response.json() if food["name"] == name]
    found: dict[str, Any] = food
    return found


async def add(client: httpx.AsyncClient, owner: Headers, path: str, **body: object) -> Any:
    """Creates a food, a meal or a diet day."""
    response = await client.post(f"/api/v1/{path}", json=body, headers=owner)
    assert response.status_code == 201, response.text
    return response.json()


def before_reading(
    container: Container, table: str, change: Callable[[], Awaitable[None]], *, nth: int = 1
) -> list[str]:
    """Runs `change` in the middle of a request, right before the nth query on this table.

    Returns what is left to wait for: an empty list once it is done.
    """
    left = [table] * nth

    def interrupt(_: object, __: object, statement: str, *___: object) -> None:
        if left and f"FROM {table}" in statement:
            left.pop()
            if not left:
                await_only(change())

    # The engine belongs to one test, and so does the listener.
    event.listen(container.database.engine.sync_engine, "before_cursor_execute", interrupt)
    return left


def count_queries(container: Container) -> Callable[[], int]:
    """Returns how many there were since the last call."""
    queries = [0]

    def note(*_: object) -> None:
        queries[0] += 1

    def counted() -> int:
        count, queries[0] = queries[0], 0
        return count

    event.listen(container.database.engine.sync_engine, "before_cursor_execute", note)
    return counted


def ago(days: int) -> str:
    """A date as the API writes it. A negative number gives a date to come."""
    return str(SystemClock().today() - timedelta(days=days))


def restocks_of(supplement: dict[str, Any]) -> str:
    return f"/api/v1/supplements/{supplement['id']}/restocks"


async def buy(
    client: httpx.AsyncClient,
    owner: Headers,
    supplement: dict[str, Any],
    purchased_on: str,
    quantity: float = 120,
) -> dict[str, Any]:
    body = {"purchased_on": purchased_on, "quantity": quantity}
    response = await client.post(restocks_of(supplement), json=body, headers=owner)
    assert response.status_code == 201, response.text
    restock: dict[str, Any] = response.json()
    assert restock == body | {"id": restock["id"]}
    return restock


async def add_ending(
    client: httpx.AsyncClient, owner: Headers, days: int, **fields: object
) -> dict[str, Any]:
    """Adds a supplement, bought in a quantity that lasts for this number of days from now."""
    supplement = await add_supplement(client, owner, **fields)
    await buy(client, owner, supplement, ago(100), 4 * (100 + days))
    return supplement


def a_photo() -> bytes:
    file = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(file, "JPEG")
    return file.getvalue()


def is_gone(response: httpx.Response) -> bool:
    """Without the right to list the bucket, S3 may answer 403 when an image does not exist."""
    return response.status_code in (403, 404)


def delete_bucket(settings: Settings) -> None:
    server = boto3.session.Session().resource(
        "s3",
        endpoint_url=str(settings.s3_endpoint_url),
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.s3_secret_access_key.get_secret_value(),
    )
    if settings.s3_bucket in [bucket.name for bucket in server.buckets.all()]:
        for image in server.Bucket(settings.s3_bucket).objects.all():
            image.delete()
        server.Bucket(settings.s3_bucket).delete()


class Mailbox:
    """The e-mails that Mailpit received from one test, from the oldest to the newest."""

    def __init__(self, settings: Settings) -> None:
        self._api = f"http://{settings.smtp_host}:8025/api/v1"
        self._query: dict[str, str | int] = {"query": f"from:{settings.email_from}", "limit": 500}

    async def read(self) -> list[dict[str, Any]]:
        async with httpx.AsyncClient() as client:
            found = (await client.get(f"{self._api}/search", params=self._query)).json()
            ids = [message["ID"] for message in reversed(found["messages"])]
            return [(await client.get(f"{self._api}/message/{each}")).json() for each in ids]

    async def last(self) -> dict[str, Any]:
        return (await self.read())[-1]

    async def last_token(self) -> str:
        """The one of the link in the last e-mail."""
        return token_in((await self.last())["Text"])

    async def empty(self) -> None:
        async with httpx.AsyncClient() as client:
            await client.delete(f"{self._api}/search", params=self._query)


def token_in(text: str) -> str:
    [token] = re.findall(r"#token=([\w.-]+)", text)
    return str(token)


def with_database(settings: Settings, url: str) -> Settings:
    return settings.model_copy(update={"database_url": SecretStr(url)})


def alembic_config(url: str) -> Config:
    return Config("alembic.ini", attributes={"database_url": url})


@contextmanager
def temporary_database(settings: Settings, suffix: str) -> Iterator[str]:
    """Creates a database next to the one of the developer, whose data stays untouched."""
    url = make_url(settings.database_url.get_secret_value())
    name = f"{url.database}_{suffix}"

    async def run(*statements: str) -> None:
        engine = create_async_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        async with engine.connect() as connection:
            for statement in statements:
                await connection.execute(text(statement))

    drop = f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'
    asyncio.run(run(drop, f'CREATE DATABASE "{name}"'))
    yield url.set(database=name).render_as_string(hide_password=False)
    asyncio.run(run(drop))
