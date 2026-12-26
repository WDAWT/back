"""The routes of the ideas and the bugs, on the real database."""

import asyncio
from collections import Counter
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from src.container import Container
from tests.integration.helpers import Headers, a_photo, add, bearer, register

FEEDBACK = "/api/v1/feedback"
IDEA = {"category": "idea", "title": "Export", "description": "To show my meals"}
STATUSES = ["pending", "in_progress", "done", "declined"]


async def send(
    client: httpx.AsyncClient, method: str, path: str, user: Headers, body: object = None
) -> httpx.Response:
    return await client.request(method, f"{FEEDBACK}{path}", json=body, headers=user)


async def set_status(
    client: httpx.AsyncClient, admin: Headers, post: dict[str, Any], status: str, **more: str
) -> dict[str, Any]:
    response = await send(client, "PUT", f"/{post['id']}/status", admin, {"status": status} | more)
    assert response.status_code == 200, response.text
    changed: dict[str, Any] = response.json()
    return changed


async def read(client: httpx.AsyncClient, user: Headers, **params: str | int) -> dict[str, Any]:
    response = await client.get(FEEDBACK, params=params, headers=user)
    assert response.status_code == 200, response.text
    page: dict[str, Any] = response.json()
    return page


def titles(page: dict[str, Any]) -> list[str]:
    return [item["title"] for item in page["items"]]


async def test_the_life_of_an_idea(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    await client.put("/api/v1/users/me/avatar", content=a_photo(), headers=alice)
    me = (await client.get("/api/v1/users/me", headers=alice)).json()

    created = await send(client, "POST", "", alice, IDEA)
    assert created.status_code == 201
    post = created.json()
    # The exact list. Before adding a field, make sure that every member may read it.
    assert post == IDEA | {
        "id": post["id"],
        "author": {"id": me["id"], "username": "Alice", "avatar_url": me["avatar_url"]},
        "status": "pending",
        "decline_reason": None,
        "votes_count": 0,
        "voted": False,
        "created_at": post["created_at"],
    }
    path = f"/{post['id']}"

    edited = await send(client, "PATCH", path, alice, {"title": "Export to PDF"})
    assert (edited.status_code, edited.json()) == (200, post | {"title": "Export to PDF"})
    voted = await send(client, "PUT", f"{path}/vote", bob)
    assert (voted.status_code, voted.json()) == (
        200,
        edited.json() | {"votes_count": 1, "voted": True},
    )
    # The same post, for someone who has not voted.
    assert (await send(client, "GET", path, alice)).json() == voted.json() | {"voted": False}

    declined = await set_status(client, admin, post, "declined", decline_reason="Too expensive")
    assert (declined["status"], declined["decline_reason"]) == ("declined", "Too expensive")
    taken_up = await set_status(client, admin, post, "in_progress")
    assert (taken_up["status"], taken_up["decline_reason"]) == ("in_progress", None)
    done = await set_status(client, admin, post, "done")
    assert await read(client, bob) == {
        "items": [done | {"voted": True}],
        "total": 1,
        "ideas_count": 1,
        "bugs_count": 0,
    }

    assert (await send(client, "DELETE", path, admin)).status_code == 204
    assert (await send(client, "GET", path, alice)).status_code == 404
    assert (await read(client, alice))["total"] == 0


@pytest.mark.parametrize("status", STATUSES)
async def test_the_rights_that_the_maintainer_approved(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers, status: str
) -> None:
    post = await add(client, alice, "feedback", **IDEA)
    before = await set_status(client, admin, post, status)
    path = f"/{post['id']}"

    async def attempt(method: str, action: str, user: Headers, body: object = None) -> object:
        response = await send(client, method, f"{path}{action}", user, body)
        return response.json()["code"] if response.is_error else response.status_code

    edit = {"title": "Something else"}
    locked = status != "pending"
    closed = status in ("done", "declined")
    assert await attempt("PATCH", "", bob, edit) == "forbidden"
    assert await attempt("PATCH", "", admin, edit) == "forbidden"
    assert await attempt("DELETE", "", bob) == "forbidden"
    for user in (alice, bob):
        assert await attempt("PUT", "/status", user, {"status": "done"}) == "forbidden"
    for method in ("PUT", "DELETE"):
        assert await attempt(method, "/vote", alice) == "forbidden"
        for user in (bob, admin):
            assert await attempt(method, "/vote", user) == ("votes_closed" if closed else 200)
    assert (await send(client, "GET", path, admin)).json() == before

    assert await attempt("PATCH", "", alice, edit) == ("feedback_locked" if locked else 200)
    can_delete = status in ("pending", "declined")
    assert await attempt("DELETE", "", alice) == (204 if can_delete else "feedback_locked")
    if not can_delete:
        assert await attempt("DELETE", "", admin) == 204


ROUTES = [
    ("GET", "", None),
    ("POST", "", IDEA),
    ("GET", "/{id}", None),
    ("PATCH", "/{id}", {"title": "Something else"}),
    ("PUT", "/{id}/status", {"status": "done"}),
    ("DELETE", "/{id}", None),
    ("PUT", "/{id}/vote", None),
    ("DELETE", "/{id}/vote", None),
]


async def test_a_visitor_is_asked_to_log_in(client: httpx.AsyncClient, alice: Headers) -> None:
    post = await add(client, alice, "feedback", **IDEA)

    for method, path, body in ROUTES:
        response = await send(client, method, path.format(id=post["id"]), {}, body)
        assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")

    assert (await read(client, alice))["items"] == [post]


async def test_an_unknown_post(client: httpx.AsyncClient, admin: Headers) -> None:
    for method, path, body in ROUTES[2:]:
        response = await send(client, method, path.format(id=uuid4()), admin, body)
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"title": " "}, "invalid_input"),
        ({"title": "x" * 101}, "invalid_input"),
        ({"description": ""}, "invalid_input"),
        ({"description": "x" * 2001}, "invalid_input"),
        ({"title": None}, "validation_error"),
        ({"description": "null \0"}, "validation_error"),
        ({"category": "question"}, "validation_error"),
        ({"category": None}, "validation_error"),
    ],
)
async def test_invalid_posts_are_refused(
    client: httpx.AsyncClient, alice: Headers, change: dict[str, object], code: str
) -> None:
    post = await add(client, alice, "feedback", **IDEA)

    for method, path in (("POST", ""), ("PATCH", f"/{post['id']}")):
        response = await send(client, method, path, alice, IDEA | change)
        assert (response.status_code, response.json()["code"]) == (422, code)

    assert (await read(client, alice))["items"] == [post]


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"status": "done", "decline_reason": "Because"}, "invalid_input"),
        ({"status": "declined", "decline_reason": "x" * 501}, "invalid_input"),
        ({"status": "resolved"}, "validation_error"),
        ({"decline_reason": "Because"}, "validation_error"),
    ],
)
async def test_invalid_statuses_are_refused(
    client: httpx.AsyncClient, admin: Headers, body: dict[str, str], code: str
) -> None:
    post = await add(client, admin, "feedback", **IDEA)

    response = await send(client, "PUT", f"/{post['id']}/status", admin, body)

    assert (response.status_code, response.json()["code"]) == (422, code)
    assert (await read(client, admin))["items"] == [post]


async def test_the_filters_the_sorts_and_the_pages(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    posts = {}
    for title, author, category, voters in (
        ("A", alice, "idea", [bob]),
        ("B", bob, "idea", []),
        ("C", alice, "bug", [bob, admin]),
        ("D", bob, "idea", [alice]),
        ("E", bob, "bug", []),
    ):
        post = await add(
            client, author, "feedback", category=category, title=title, description="d"
        )
        posts[title] = post
        for voter in voters:
            assert (await send(client, "PUT", f"/{post['id']}/vote", voter)).status_code == 200
    await set_status(client, admin, posts["C"], "done")

    async def found(**params: str | int) -> str:
        page = await read(client, bob, **params)
        assert (page["ideas_count"], page["bugs_count"]) == (3, 2)
        return f"{''.join(titles(page))} of {page['total']}"

    # The most votes first, then the newest: the votes of a closed post still count.
    assert await found() == "CDAEB of 5"
    assert await found(sort="date") == "EDCBA of 5"
    assert await found(category="idea") == "DAB of 3"
    assert await found(category="bug", sort="date") == "EC of 2"
    assert await found(status="done") == "C of 1"
    assert await found(status="pending", category="bug") == "E of 1"
    assert await found(mine="true") == "DEB of 3"
    assert await found(limit=2, offset=1) == "DA of 5"
    assert await found(offset=9) == " of 5"
    # Each one once, whatever the size of the pages.
    pages = [titles(await read(client, bob, limit=2, offset=offset)) for offset in (0, 2, 4)]
    assert [title for page in pages for title in page] == list("CDAEB")
    for params in ({"sort": "title"}, {"status": "new"}, {"category": "x"}, {"limit": "101"}):
        assert (await client.get(FEEDBACK, params=params, headers=bob)).status_code == 422


async def test_posts_sent_at_the_same_moment_keep_their_order(
    client: httpx.AsyncClient, container: Container, alice: Headers
) -> None:
    for number in range(12):
        await add(client, alice, "feedback", **IDEA | {"title": f"{number}"})
    async with container.database.engine.begin() as connection:
        await connection.execute(text("UPDATE feedback_posts SET created_at = now()"))

    for sort in ("votes", "date"):
        pages = [
            await read(client, alice, sort=sort, limit=5, offset=offset) for offset in (0, 5, 10)
        ]
        found = [item["id"] for page in pages for item in page["items"]]
        assert len(found) == 12
        assert found == sorted(found)


async def test_the_longest_texts(client: httpx.AsyncClient, admin: Headers) -> None:
    longest = {"title": "é" * 100, "description": "é" * 2000}

    post = await add(client, admin, "feedback", **IDEA | longest)
    declined = await set_status(client, admin, post, "declined", decline_reason="é" * 500)

    assert declined == post | {"status": "declined", "decline_reason": "é" * 500}
    assert post == post | longest


async def test_taking_one_vote_back_keeps_the_others(
    client: httpx.AsyncClient, alice: Headers, bob: Headers
) -> None:
    posts = [await add(client, alice, "feedback", **IDEA) for _ in range(2)]
    for post in posts:
        await send(client, "PUT", f"/{post['id']}/vote", bob)

    await send(client, "DELETE", f"/{posts[0]['id']}/vote", bob)

    page = await read(client, bob)
    assert [(item["id"], item["voted"]) for item in page["items"]] == [
        (posts[1]["id"], True),
        (posts[0]["id"], False),
    ]


async def test_five_votes_at_once_count_once(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    post = await add(client, alice, "feedback", **IDEA)
    path = f"/{post['id']}/vote"

    answers = await asyncio.gather(
        *(send(client, "PUT", path, voter) for voter in (bob, admin) for _ in range(5))
    )

    assert {answer.status_code for answer in answers} == {200}
    assert (await read(client, bob))["items"][0]["votes_count"] == 2
    answers = await asyncio.gather(*(send(client, "DELETE", path, bob) for _ in range(5)))
    assert {(answer.status_code, answer.json()["votes_count"]) for answer in answers} == {(200, 1)}


async def test_a_post_is_either_taken_up_or_deleted(
    client: httpx.AsyncClient, alice: Headers, admin: Headers
) -> None:
    outcomes: Counter[tuple[int, int]] = Counter()
    for _ in range(15):
        post = await add(client, alice, "feedback", **IDEA)
        start, deletion = await asyncio.gather(
            send(client, "PUT", f"/{post['id']}/status", admin, {"status": "in_progress"}),
            send(client, "DELETE", f"/{post['id']}", alice),
        )
        outcomes[start.status_code, deletion.status_code] += 1

    assert outcomes.keys() <= {(200, 409), (404, 204)}
    assert (await read(client, alice))["total"] == outcomes[200, 409]


async def test_an_edit_never_changes_a_post_that_was_taken_up(
    client: httpx.AsyncClient, alice: Headers, admin: Headers
) -> None:
    for number in range(15):
        post = await add(client, alice, "feedback", **IDEA)
        path, title = f"/{post['id']}", f"Edit {number}"
        start, edit = await asyncio.gather(
            send(client, "PUT", f"{path}/status", admin, {"status": "in_progress"}),
            send(client, "PATCH", path, alice, {"title": title}),
        )

        assert start.status_code == 200
        saved = (await send(client, "GET", path, admin)).json()
        # What the admin read when starting is what stays.
        assert saved == start.json()
        if edit.status_code == 200:
            assert saved["title"] == title
        else:
            assert (edit.status_code, edit.json()["code"]) == (409, "feedback_locked")
            assert saved["title"] == IDEA["title"]


async def test_a_vote_never_lands_on_a_closed_post(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    for _ in range(15):
        post = await add(client, alice, "feedback", **IDEA)
        closing, vote = await asyncio.gather(
            send(client, "PUT", f"/{post['id']}/status", admin, {"status": "done"}),
            send(client, "PUT", f"/{post['id']}/vote", bob),
        )

        assert closing.status_code == 200
        assert vote.status_code in (200, 409)
        saved = (await send(client, "GET", f"/{post['id']}", bob)).json()
        assert saved["votes_count"] == closing.json()["votes_count"]
        assert saved["voted"] is (vote.status_code == 200)


@pytest.mark.parametrize("deleted_by_admin", [False, True])
async def test_what_stays_of_a_deleted_account(
    client: httpx.AsyncClient, bob: Headers, admin: Headers, deleted_by_admin: bool
) -> None:
    alice = bearer(await register(client, "Alice"))
    posts = {}
    for status in STATUSES:
        post = await add(client, alice, "feedback", **IDEA | {"title": status})
        assert (await send(client, "PUT", f"/{post['id']}/vote", bob)).status_code == 200
        posts[status] = await set_status(client, admin, post, status)
    of_bob = await add(client, bob, "feedback", **IDEA | {"title": "Of Bob"})
    for voter in (alice, admin):
        await send(client, "PUT", f"/{of_bob['id']}/vote", voter)

    alice_id = posts["pending"]["author"]["id"]
    path = f"/api/v1/users/{alice_id}" if deleted_by_admin else "/api/v1/users/me"
    deleted = await client.delete(path, headers=admin if deleted_by_admin else alice)
    assert deleted.status_code == 204

    page = await read(client, bob, sort="date")
    assert titles(page) == ["Of Bob", "done", "in_progress"]
    # Only the name has gone, and the votes that Alice gave.
    assert page["items"][1:] == [
        posts[status] | {"author": None, "voted": True} for status in ("done", "in_progress")
    ]
    assert page["items"][0]["votes_count"] == 1
    # A post without an author belongs to nobody, not even to those who have none.
    assert (await read(client, bob, mine="true"))["total"] == 1
    refused = await send(client, "DELETE", f"/{posts['in_progress']['id']}", bob)
    assert refused.status_code == 403
    changed = await set_status(client, admin, posts["in_progress"], "done")
    assert changed["author"] is None


async def test_leaving_while_an_admin_takes_up_a_post(
    client: httpx.AsyncClient, admin: Headers
) -> None:
    for number in range(8):
        alice = bearer(await register(client, f"Alice{number}"))
        post = await add(client, alice, "feedback", **IDEA | {"title": f"{number}"})
        start, deletion = await asyncio.gather(
            send(client, "PUT", f"/{post['id']}/status", admin, {"status": "in_progress"}),
            client.delete("/api/v1/users/me", headers=alice),
        )

        assert deletion.status_code == 204
        found = await send(client, "GET", f"/{post['id']}", admin)
        assert (start.status_code, found.status_code) in {(200, 200), (404, 404)}
        if found.status_code == 200:
            assert found.json()["author"] is None


async def test_two_accounts_deleted_at_once_with_votes_for_each_other(
    client: httpx.AsyncClient, admin: Headers
) -> None:
    for round_number in range(8):
        people = [
            bearer(await register(client, f"{name}{round_number}")) for name in ("Ann", "Ben")
        ]
        for author, voter in (people, reversed(people)):
            for _ in range(3):
                post = await add(client, author, "feedback", **IDEA)
                await send(client, "PUT", f"/{post['id']}/vote", voter)

        answers = await asyncio.gather(
            *(client.delete("/api/v1/users/me", headers=person) for person in people)
        )

        assert [answer.status_code for answer in answers] == [204, 204]
    assert (await read(client, admin))["total"] == 0


async def test_deleting_an_account_with_more_posts_than_a_query_takes_values(
    client: httpx.AsyncClient, container: Container, alice: Headers, admin: Headers
) -> None:
    await add(client, alice, "feedback", **IDEA)
    async with container.database.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO feedback_posts SELECT gen_random_uuid(), author_id, category, title,"
                " description, status, decline_reason, created_at, updated_at"
                " FROM feedback_posts, generate_series(1, 33000)"
            )
        )

    assert (await client.delete("/api/v1/users/me", headers=alice)).status_code == 204

    assert (await read(client, admin))["total"] == 0
