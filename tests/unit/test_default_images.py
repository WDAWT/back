"""The default images: their catalogue, their files, and what finds each of them."""

import io
from collections import Counter
from pathlib import Path

import pytest
from PIL import Image

from src.adapters.default_images import packaged_images
from src.adapters.default_images.packaged_images import FILES, PackagedDefaultImages
from src.domain.model.automatic_image import automatic_image, image_named
from src.domain.model.default_image import (
    DEFAULT_IMAGES,
    NAMED_IMAGES,
    PLAIN_IMAGES,
    DefaultImage,
)
from src.domain.model.supplement import DoseUnit

BASE = "https://api.example/images"


def test_each_image_is_there_once_with_its_file() -> None:
    images = [*NAMED_IMAGES, *PLAIN_IMAGES]

    assert [
        each for each, count in Counter(image.id for image in images).items() if count > 1
    ] == []
    assert {path.name for path in FILES.iterdir()} == {f"{image.id}.webp" for image in images}
    assert all(len(image.id) <= 50 for image in images), "the column holds 50 characters"


def test_the_files_are_small_and_have_the_same_shape() -> None:
    for path in FILES.iterdir():
        content = path.read_bytes()
        with Image.open(io.BytesIO(content)) as image:
            assert (path.name, image.format, image.size) == (path.name, "WEBP", (800, 600))
        assert len(content) < 20_000, path.name


@pytest.mark.parametrize("image", NAMED_IMAGES, ids=lambda image: image.id)
def test_an_image_is_found_by_its_names_and_its_keywords(image: DefaultImage) -> None:
    texts = [image.name, image.name_en, *image.keywords]

    found = {text: image_named(text) for text in texts}

    assert found == dict.fromkeys(texts, image.id)


@pytest.mark.parametrize(
    ("name", "image"),
    [
        # Accents, capitals, plurals and punctuation.
        ("CRÉATINE MONOHYDRATE", "creatine"),
        ("creatine", "creatine"),
        ("Magnésium (test)", "magnesium"),
        ("Probiotiques", "probiotics"),
        ("oméga-3", "omega-3"),
        # Words in one or in several pieces.
        ("Omega3 1000mg", "omega-3"),
        ("VitamineD3", "vitamin-d"),
        ("Vit C", "vitamin-c"),
        ("vitamine d 3", "vitamin-d"),
        ("Pré-entraînement", "pre-workout"),
        ("MassGainer", "mass-gainer"),
        ("β-alanine", "beta-alanine"),
        # The most precise one wins.
        ("Super Whey", "whey"),
        ("Super Whey Masse", "mass-gainer"),
        ("Clear Whey Isolate", "clear-whey"),
        ("Protéine de pois", "plant-protein"),
        ("Oméga 3-6-9", "omega-3-6-9"),
        ("Vitamine D3 + K2", "vitamin-d3-k2"),
        ("Vitamines du groupe B", "vitamin-b-complex"),
        # Numbers are never mixed up.
        ("Vitamine B1", "vitamin-b1"),
        ("Vitamine B12", "vitamin-b12"),
        ("Oméga 6", "omega-6"),
        # The first one named wins.
        ("Magnésium + Vitamine B6", "magnesium"),
        ("Zinc & Vitamine C", "zinc"),
        ("Vitamine C + Zinc", "vitamin-c"),
        ("Bisglycinate de fer", "iron"),
        # Typing mistakes.
        ("Magnesuim", "magnesium"),
        ("Ashwaganda", "ashwagandha"),
        ("creatin", "creatine"),
        ("Mélatonnine", "melatonin"),
        # One letter apart, and not the same thing.
        ("Caféine", "caffeine"),
        ("Caséine", "casein"),
        ("Prébiotiques", "prebiotics"),
        ("Zéro Lactose Whey", "whey"),
        # Nothing suits them.
        ("Kératine", None),
        ("Glucosamine", None),
        ("Sperm de farine", None),
        ("Barre protéinée", None),
        ("Thé vert", None),
        ("D", None),
        ("💊", None),
        (" ", None),
        ("", None),
    ],
)
def test_the_image_that_a_name_finds(name: str, image: str | None) -> None:
    assert image_named(name) == image


@pytest.mark.parametrize("unit", DoseUnit)
def test_a_name_that_finds_nothing_gets_the_image_of_its_unit(unit: DoseUnit) -> None:
    assert automatic_image("Tribulus", unit) in PLAIN_IMAGES
    assert automatic_image("Super Whey", unit) == DEFAULT_IMAGES["whey"]


def test_what_is_counted_is_what_is_drawn() -> None:
    drawn = {unit: automatic_image("?", unit).id for unit in DoseUnit}

    assert drawn == {
        DoseUnit.CAPSULE: "capsules",
        DoseUnit.TABLET: "tablets",
        DoseUnit.GRAM: "powder",
        DoseUnit.SCOOP: "powder",
        DoseUnit.MILLILITER: "liquid",
        DoseUnit.DROP: "liquid",
        DoseUnit.SACHET: "sachets",
    }


def test_an_address_changes_with_the_content(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    before = PackagedDefaultImages(BASE)
    for path in FILES.iterdir():
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "whey.webp").write_bytes(b"corrected")
    monkeypatch.setattr(packaged_images, "FILES", tmp_path)

    after = PackagedDefaultImages(BASE)

    changed = [each for each in DEFAULT_IMAGES if after.public_url(each) != before.public_url(each)]
    assert changed == ["whey"]
    name = after.public_url("whey").removeprefix(f"{BASE}/")
    assert after.read(name) == b"corrected"
    assert before.read(name) is None
