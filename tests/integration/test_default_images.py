"""The default images through the API: reading them, and giving one to a supplement."""

from typing import Any

import httpx
import pytest

from src.container import Container
from src.domain.model.default_image import DEFAULT_IMAGES
from tests.integration.helpers import (
    MAGNESIUM,
    Headers,
    a_photo,
    add,
    add_supplement,
    is_gone,
)

API = "/api/v1"
WHEY = MAGNESIUM | {"name": "Super Whey"}


@pytest.fixture
async def urls(client: httpx.AsyncClient) -> dict[str, str]:
    """The address of each default image."""
    images = (await client.get(f"{API}/default-images")).json()
    return {image["id"]: image["url"] for image in images}


def path(supplement: dict[str, Any]) -> str:
    return f"{API}/supplements/{supplement['id']}"


async def load(client: httpx.AsyncClient, container: Container, url: str) -> httpx.Response:
    """At its public address, which leads to the API."""
    base = str(container.settings.api_public_url).rstrip("/")
    assert url.startswith(f"{base}/")
    return await client.get(url.removeprefix(base))


async def test_a_visitor_reads_the_catalogue_and_loads_every_image(
    client: httpx.AsyncClient, container: Container
) -> None:
    response = await client.get(f"{API}/default-images")

    images = response.json()
    assert (response.status_code, [image["id"] for image in images]) == (200, [*DEFAULT_IMAGES])
    assert images[0] == {
        "id": "whey",
        "name": "Whey",
        "name_en": "Whey",
        "keywords": ["protéine", "protein", "isolate", "isolat"],
        "url": images[0]["url"],
    }
    for image in images:
        loaded = await load(client, container, image["url"])
        assert (loaded.status_code, loaded.headers["content-type"]) == (200, "image/webp")
        assert loaded.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert loaded.content.startswith(b"RIFF")


@pytest.mark.parametrize("name", ["whey.webp", "whey-0000000000.webp", "..%2F..%2Fconfig.webp"])
async def test_an_address_that_is_not_the_one_of_an_image(
    client: httpx.AsyncClient, name: str
) -> None:
    response = await client.get(f"{API}/default-images/{name}")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


@pytest.mark.parametrize(
    ("name", "dose_unit", "image"),
    [
        ("Super Whey Masse", "scoop", "mass-gainer"),
        ("Tribulus", "drop", "liquid"),
        ("", "gram", "powder"),
    ],
)
async def test_the_automatic_image_of_a_name(
    client: httpx.AsyncClient, urls: dict[str, str], name: str, dose_unit: str, image: str
) -> None:
    params = {"name": name, "dose_unit": dose_unit}
    response = await client.get(f"{API}/default-images/automatic", params=params)

    assert response.status_code == 200
    assert (response.json()["id"], response.json()["url"]) == (image, urls[image])


@pytest.mark.parametrize(
    "params",
    [
        {"name": "Zinc"},
        {"name": "Zinc", "dose_unit": "ton"},
        {"name": "a" * 101, "dose_unit": "drop"},
    ],
)
async def test_an_automatic_image_needs_a_name_and_a_unit(
    client: httpx.AsyncClient, params: dict[str, str]
) -> None:
    response = await client.get(f"{API}/default-images/automatic", params=params)

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")


async def test_a_supplement_always_has_an_image(
    client: httpx.AsyncClient, alice: Headers, urls: dict[str, str]
) -> None:
    def image_of(supplement: dict[str, Any]) -> tuple[str, str, str | None]:
        return supplement["image_url"], supplement["image_source"], supplement["default_image"]

    created = await add_supplement(client, alice, name="Super Whey")
    assert image_of(created) == (urls["whey"], "automatic", None)

    # The image follows the name.
    renamed = await client.patch(path(created), json={"name": "Super Whey Masse"}, headers=alice)
    assert image_of(renamed.json()) == (urls["mass-gainer"], "automatic", None)

    chosen = await client.patch(path(created), json={"default_image": "casein"}, headers=alice)
    assert image_of(chosen.json()) == (urls["casein"], "chosen", "casein")
    renamed = await client.patch(path(created), json={"name": "Super Whey"}, headers=alice)
    assert image_of(renamed.json()) == (urls["casein"], "chosen", "casein")

    [mine] = (await client.get(f"{API}/users/me/supplements", headers=alice)).json()
    public = (await client.get(path(created))).json()
    assert image_of(mine) == image_of(public) == image_of(renamed.json())

    cleared = await client.patch(path(created), json={"default_image": None}, headers=alice)
    assert image_of(cleared.json()) == (urls["whey"], "automatic", None)


async def test_a_default_image_is_chosen_when_the_supplement_is_created(
    client: httpx.AsyncClient, alice: Headers, urls: dict[str, str]
) -> None:
    created = await add_supplement(client, alice, name="Mystery", default_image="zinc")

    assert (created["image_url"], created["image_source"]) == (urls["zinc"], "chosen")

    response = await client.delete(f"{path(created)}/image", headers=alice)
    assert response.status_code == 204
    assert (await client.get(path(created))).json()["image_url"] == urls["capsules"]


async def test_a_photo_and_a_default_image_replace_each_other(
    client: httpx.AsyncClient,
    container: Container,
    anonymous: httpx.AsyncClient,
    alice: Headers,
    bob: Headers,
    urls: dict[str, str],
) -> None:
    created = await add_supplement(client, alice, default_image="zinc")
    other = await add_supplement(client, bob, default_image="zinc")

    sent = await client.put(f"{path(created)}/image", content=a_photo(), headers=alice)
    photo = (await client.get(path(created))).json()
    assert (photo["image_url"], photo["image_source"]) == (sent.json()["url"], "photo")
    assert photo["default_image"] is None

    chosen = await client.patch(path(created), json={"default_image": "zinc"}, headers=alice)
    assert chosen.json()["image_url"] == urls["zinc"]
    assert is_gone(await anonymous.get(sent.json()["url"]))

    # What everyone shares never goes away with the image of one supplement.
    await client.delete(f"{path(created)}/image", headers=alice)
    await client.delete(path(created), headers=alice)
    assert (await client.get(path(other))).json()["image_url"] == urls["zinc"]
    assert (await load(client, container, urls["zinc"])).status_code == 200


@pytest.mark.parametrize("image", ["plutonium", "", "../whey", "a" * 300])
async def test_a_default_image_that_does_not_exist_is_refused(
    client: httpx.AsyncClient, alice: Headers, image: object
) -> None:
    created = await add_supplement(client, alice)

    edited = await client.patch(path(created), json={"default_image": image}, headers=alice)
    added = await client.post(
        f"{API}/supplements", json=MAGNESIUM | {"default_image": image}, headers=alice
    )

    for response in (edited, added):
        assert (response.status_code, response.json()["code"]) == (422, "invalid_input")
    assert (await client.get(path(created))).json() == created


async def test_only_the_owner_chooses_the_image(
    client: httpx.AsyncClient, alice: Headers, bob: Headers, admin: Headers
) -> None:
    created = await add_supplement(client, alice)

    for headers, status in ((None, 401), (bob, 403), (admin, 403)):
        body = {"default_image": "zinc"}
        response = await client.patch(path(created), json=body, headers=headers)
        assert response.status_code == status

    assert (await client.get(path(created))).json() == created


async def test_a_meal_and_a_day_show_the_same_image(
    client: httpx.AsyncClient, alice: Headers, urls: dict[str, str]
) -> None:
    whey = await add_supplement(client, alice, **WHEY)
    chosen = await add_supplement(client, alice, default_image="zma")
    items = [{"supplement_id": each["id"], "quantity": 1} for each in (whey, chosen)]
    meal = await add(client, alice, "meals", name="Shake", supplements=items)
    day = await add(
        client, alice, "diet-days", name="Monday", meals=[{"meal_id": meal["id"], "time": "08:00"}]
    )

    for shown in (meal, day["meals"][0]["meal"]):
        images = [each["supplement"]["image_url"] for each in shown["supplements"]]
        assert images == [urls["whey"], urls["zma"]]
