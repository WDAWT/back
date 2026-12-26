"""The routes of the profiles, on the real database and the real storage."""

import asyncio
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import text

from src.adapters.sqlalchemy.refresh_token_repository import SqlAlchemyRefreshTokenRepository
from src.container import Container
from src.domain.model.image import MAX_FILE_BYTES, ImageSlot
from src.domain.model.token import RefreshToken
from tests.integration.helpers import PASSWORD, a_photo, bearer, is_gone, register

USERS = "/api/v1/users"
ME = f"{USERS}/me"
IMAGES = [f"{ME}/avatar", f"{ME}/background"]


async def my_id(client: httpx.AsyncClient, headers: dict[str, str]) -> UUID:
    return UUID((await client.get(ME, headers=headers)).json()["id"])


async def an_admin(client: httpx.AsyncClient, container: Container) -> dict[str, str]:
    """The headers of an admin."""
    await container.auth.create_admin("root@example.com", "Root", PASSWORD)
    credentials = {"email": "root@example.com", "password": PASSWORD}
    return bearer((await client.post("/api/v1/auth/login", json=credentials)).json())


async def test_what_everyone_sees_and_what_only_the_owner_sees(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient
) -> None:
    headers = bearer(await register(client))
    edited = await client.patch(ME, json={"restock_reminders_enabled": True}, headers=headers)
    avatar, background = [
        (await client.put(path, content=a_photo(), headers=headers)).json()["url"]
        for path in IMAGES
    ]

    mine = await client.get(ME, headers=headers)
    # From here on, a visitor: no token is sent.
    page = await client.get(USERS)
    public = await client.get(f"{USERS}/{mine.json()['id']}")

    # The exact lists. Before adding a public field, make sure that everyone may read it.
    shown = {
        "id": mine.json()["id"],
        "username": "Alice",
        "avatar_url": avatar,
        "supplements_count": 0,
        "meals_count": 0,
        "diet_days_count": 0,
    }
    assert page.json() == {"items": [shown], "total": 1}
    assert public.json() == shown | {"background_url": background}
    assert mine.json() == public.json() | {
        "email": "alice@example.com",
        "email_verified": False,
        "roles": ["user"],
        "restock_reminders_enabled": True,
        "health_frequency": "daily",
        "health_shared": True,
        "created_at": edited.json()["created_at"],
    }
    assert [r.status_code for r in (edited, mine, page, public)] == [200, 200, 200, 200]
    for url in (avatar, background):
        assert (await anonymous.get(url)).headers["content-type"] == "image/webp"


async def test_a_new_profile_has_no_image(client: httpx.AsyncClient) -> None:
    mine = (await client.get(ME, headers=bearer(await register(client)))).json()
    public = (await client.get(f"{USERS}/{mine['id']}")).json()

    assert (public["avatar_url"], public["background_url"]) == (None, None)
    assert (mine["avatar_url"], mine["background_url"]) == (None, None)
    assert mine["restock_reminders_enabled"] is False
    assert (mine["health_frequency"], mine["health_shared"]) == ("daily", True)


@pytest.mark.parametrize(
    ("body", "changed"),
    [
        ({}, {}),
        ({"username": " Élodie "}, {"username": "Élodie"}),
        # The username belongs to Alice: changing its case is not a conflict with herself.
        ({"username": "aLICE"}, {"username": "aLICE"}),
        ({"restock_reminders_enabled": True}, {"restock_reminders_enabled": True}),
        ({"health_frequency": "weekly"}, {"health_frequency": "weekly"}),
        ({"health_shared": False}, {"health_shared": False}),
    ],
)
async def test_editing_a_profile_only_changes_what_is_sent(
    client: httpx.AsyncClient, body: dict[str, object], changed: dict[str, object]
) -> None:
    headers = bearer(await register(client))
    before = (await client.get(ME, headers=headers)).json()

    edited = await client.patch(ME, json=body, headers=headers)

    assert edited.status_code == 200
    assert edited.json() == before | changed
    assert (await client.get(ME, headers=headers)).json() == edited.json()


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"username": "bOB"}, 409, "username_taken"),
        ({"username": "Al"}, 422, "invalid_username"),
        ({"username": None}, 422, "validation_error"),
        ({"username": "Ali\0ce"}, 422, "validation_error"),
        ({"restock_reminders_enabled": None}, 422, "validation_error"),
        ({"restock_reminders_enabled": "maybe"}, 422, "validation_error"),
        ({"health_frequency": "monthly"}, 422, "validation_error"),
        ({"health_frequency": None}, 422, "validation_error"),
        ({"health_shared": None}, 422, "validation_error"),
    ],
)
async def test_refused_changes(
    client: httpx.AsyncClient, body: dict[str, object], status: int, code: str
) -> None:
    await register(client, "Bob")
    headers = bearer(await register(client))
    before = (await client.get(ME, headers=headers)).json()

    response = await client.patch(ME, json=body, headers=headers)

    assert response.status_code == status
    assert response.json()["code"] == code
    assert (await client.get(ME, headers=headers)).json() == before


@pytest.mark.parametrize("path", IMAGES)
async def test_replacing_then_removing_an_image(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient, path: str
) -> None:
    headers = bearer(await register(client))
    field = f"{path.rsplit('/')[-1]}_url"

    first = await client.put(path, content=a_photo(), headers=headers)
    second = await client.put(path, content=a_photo(), headers=headers)

    assert (first.status_code, second.status_code) == (200, 200)
    assert second.json().keys() == {"url"}
    assert (await client.get(ME, headers=headers)).json()[field] == second.json()["url"]
    assert is_gone(await anonymous.get(first.json()["url"]))
    assert (await anonymous.get(second.json()["url"])).status_code == 200

    # The second time, there is nothing left to remove.
    for _ in range(2):
        assert (await client.delete(path, headers=headers)).status_code == 204
    assert (await client.get(ME, headers=headers)).json()[field] is None
    assert is_gone(await anonymous.get(second.json()["url"]))


@pytest.mark.parametrize("path", IMAGES)
@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"not an image", "invalid_image"),
        (b"", "invalid_image"),
        (b"x" * (MAX_FILE_BYTES + 1), "image_too_large"),
    ],
    ids=["text", "empty", "over 5 MB"],
)
async def test_refused_images(
    client: httpx.AsyncClient, path: str, content: bytes, code: str
) -> None:
    headers = bearer(await register(client))

    response = await client.put(path, content=content, headers=headers)

    assert response.status_code == 422
    assert response.json()["code"] == code


async def test_simultaneous_uploads_leave_one_image(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient
) -> None:
    headers = bearer(await register(client))

    responses = await asyncio.gather(
        *(client.put(IMAGES[0], content=a_photo(), headers=headers) for _ in range(4))
    )

    shown = (await client.get(ME, headers=headers)).json()["avatar_url"]
    left = [
        response.json()["url"]
        for response in responses
        if not is_gone(await anonymous.get(response.json()["url"]))
    ]
    assert left == [shown]


async def test_a_visitor_is_asked_to_log_in(client: httpx.AsyncClient) -> None:
    # Too large for an image: the answer comes before the file is read.
    file = b"x" * (MAX_FILE_BYTES + 1)

    responses = [
        await client.get(ME),
        await client.patch(ME, json={}),
        await client.delete(ME),
        await client.delete(f"{USERS}/{uuid4()}"),
        *[await client.put(path, content=file) for path in IMAGES],
        *[await client.delete(path) for path in IMAGES],
    ]

    assert [response.status_code for response in responses] == [401] * 8
    assert {response.json()["code"] for response in responses} == {"invalid_access_token"}


async def test_deleting_an_account_deletes_its_data_and_its_images(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient, container: Container
) -> None:
    alice, bob = await register(client), await register(client, "Bob")
    alice_id, bob_id = [await my_id(client, bearer(tokens)) for tokens in (alice, bob)]
    storage = container.image_storage
    deleted, kept = [
        [
            *[
                (await client.put(path, content=a_photo(), headers=bearer(tokens))).json()["url"]
                for path in IMAGES
            ],
            storage.public_url(ImageSlot.supplement(user_id, uuid4()).new_key()),
        ]
        for tokens, user_id in ((alice, alice_id), (bob, bob_id))
    ]
    for url in (deleted[-1], kept[-1]):
        await storage.upload(url.removeprefix(storage.public_url("")), b"bottle")
    for url in deleted + kept:
        assert (await anonymous.get(url)).status_code == 200

    response = await client.delete(ME, headers=bearer(alice))

    assert response.status_code == 204
    for url in deleted:
        assert is_gone(await anonymous.get(url))
    for url in kept:
        assert (await anonymous.get(url)).status_code == 200
    assert (await client.get(f"{USERS}/{alice_id}")).status_code == 404
    assert [user["username"] for user in (await client.get(USERS)).json()["items"]] == ["Bob"]

    # Both tokens of Alice are now useless, and her address is free again.
    assert (await client.get(ME, headers=bearer(alice))).status_code == 401
    refresh = {"refresh_token": alice["refresh_token"]}
    assert (await client.post("/api/v1/auth/refresh", json=refresh)).status_code == 401
    async with container.database.engine.connect() as connection:
        owners = await connection.scalars(text("SELECT DISTINCT user_id FROM refresh_tokens"))
        assert owners.all() == [bob_id]
    await register(client)


async def test_nothing_is_deleted_if_the_storage_does_not_answer(
    client: httpx.AsyncClient, container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(prefix: str) -> None:
        raise ConnectionError("storage unreachable")

    alice = await register(client)
    with monkeypatch.context() as patch:
        patch.setattr(container.image_storage, "delete_prefix", fail)
        with pytest.raises(ConnectionError):
            await client.delete(ME, headers=bearer(alice))

    # The account still works, session included, and can be deleted later.
    refresh = {"refresh_token": alice["refresh_token"]}
    renewed = await client.post("/api/v1/auth/refresh", json=refresh)
    assert renewed.status_code == 200
    assert (await client.delete(ME, headers=bearer(renewed.json()))).status_code == 204


async def test_an_account_deleted_during_an_upload_leaves_no_image(
    client: httpx.AsyncClient,
    anonymous: httpx.AsyncClient,
    container: Container,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = bearer(await register(client))
    upload = container.image_storage.upload
    urls: list[str] = []

    async def slow_upload(key: str, content: bytes) -> None:
        # The worst moment: the images are already deleted when this one arrives.
        assert (await client.delete(ME, headers=headers)).status_code == 204
        await upload(key, content)
        urls.append(container.image_storage.public_url(key))
        assert (await anonymous.get(urls[0])).status_code == 200

    monkeypatch.setattr(container.image_storage, "upload", slow_upload)

    response = await client.put(IMAGES[0], content=a_photo(), headers=headers)

    assert response.status_code == 404
    assert is_gone(await anonymous.get(urls[0]))
    assert (await client.get(USERS)).json() == {"items": [], "total": 0}


async def test_an_account_is_deleted_even_if_its_session_is_being_renewed(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice = await register(client)
    add = SqlAlchemyRefreshTokenRepository.add
    deletions: list[asyncio.Task[httpx.Response]] = []

    async def slow_add(repository: SqlAlchemyRefreshTokenRepository, token: RefreshToken) -> None:
        # The worst moment: the old token is revoked and the new one is not saved yet.
        deletions.append(asyncio.create_task(client.delete(ME, headers=bearer(alice))))
        await asyncio.sleep(0.3)
        await add(repository, token)

    monkeypatch.setattr(SqlAlchemyRefreshTokenRepository, "add", slow_add)

    refresh = {"refresh_token": alice["refresh_token"]}
    renewed = await client.post("/api/v1/auth/refresh", json=refresh)

    assert renewed.status_code == 200
    assert (await deletions[0]).status_code == 204
    assert (await client.get(ME, headers=bearer(renewed.json()))).status_code == 401


async def test_only_an_admin_deletes_the_account_of_someone_else(
    client: httpx.AsyncClient, anonymous: httpx.AsyncClient, container: Container
) -> None:
    admin = await an_admin(client, container)
    alice, bob = bearer(await register(client)), bearer(await register(client, "Bob"))
    avatar = (await client.put(IMAGES[0], content=a_photo(), headers=bob)).json()["url"]
    target = f"{USERS}/{await my_id(client, bob)}"

    refused = await client.delete(target, headers=alice)

    assert refused.status_code == 403
    assert refused.json()["code"] == "forbidden"
    assert (await client.get(target)).status_code == 200

    assert (await client.delete(target, headers=admin)).status_code == 204

    assert (await client.get(ME, headers=bob)).status_code == 401
    assert is_gone(await anonymous.get(avatar))
    again = await client.delete(target, headers=admin)
    assert (again.status_code, again.json()["code"]) == (404, "not_found")


async def test_an_unknown_profile(client: httpx.AsyncClient) -> None:
    missing = await client.get(f"{USERS}/{uuid4()}")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")

    malformed = await client.get(f"{USERS}/alice")
    assert (malformed.status_code, malformed.json()["code"]) == (422, "validation_error")


async def test_browsing_shows_everyone_once_in_order(
    client: httpx.AsyncClient, container: Container
) -> None:
    async with container.database.engine.begin() as connection:
        # Faster than registering: no password to hash.
        await connection.execute(
            text(
                "INSERT INTO users SELECT gen_random_uuid(), lower(name) || '@example.com', name,"
                " 'hash', '{user}', NULL, NULL, false, now(), now()"
                " FROM unnest(CAST(:names AS text[])) AS name"
            ),
            {"names": ["bob", "Eve", "Alice", "dave", "Carol", "Frank", "grace"]},
        )

    pages = [
        (await client.get(USERS, params={"limit": 3, "offset": offset})).json()
        for offset in (0, 3, 6, 9)
    ]

    assert [[user["username"] for user in page["items"]] for page in pages] == [
        ["Alice", "bob", "Carol"],
        ["dave", "Eve", "Frank"],
        ["grace"],
        [],
    ]
    assert {page["total"] for page in pages} == {7}


async def test_a_page_has_20_users_by_default(
    client: httpx.AsyncClient, container: Container
) -> None:
    async with container.database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users SELECT gen_random_uuid(), n || '@example.com', 'user ' || n,"
                " 'hash', '{user}', NULL, NULL, false, now(), now() FROM generate_series(1, 25) n"
            )
        )

    page = (await client.get(USERS)).json()

    assert (len(page["items"]), page["total"]) == (20, 25)


async def test_a_page_that_cannot_exist_is_refused(client: httpx.AsyncClient) -> None:
    for query in ("limit=0", "limit=101", "offset=-1", f"offset={2**63}", "limit=all"):
        response = await client.get(f"{USERS}?{query}")

        assert response.status_code == 422, query
        assert response.json()["code"] == "validation_error"
