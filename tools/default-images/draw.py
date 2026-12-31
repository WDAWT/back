"""Draws the default images of the supplements: see README.md, in this folder."""

import argparse
import io
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from containers import HEIGHT, WIDTH, svg
from drawings import DRAWINGS
from PIL import Image

HERE = Path(__file__).parent
IMAGES = HERE.parents[1] / "src/adapters/default_images/files"
PAGE = """<!doctype html><meta charset="utf-8"><style>
@font-face {{ font-family: Figtree; src: url("{font}"); font-weight: 300 900 }}
body {{ margin: 0 }} svg {{ display: block }}
text {{ font-family: Figtree, "Liberation Serif", serif; font-weight: 800 }}
</style>{svg}"""


def draw(browser: str, name: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        image = _screenshot(browser, name, Path(folder))
    (IMAGES / f"{name}.webp").write_bytes(image)
    sys.stdout.write(f"{name}\n")


def _screenshot(browser: str, name: str, folder: Path) -> bytes:
    page, picture = folder / "page.html", folder / "picture.png"
    page.write_text(PAGE.format(font=(HERE / "figtree.woff2").as_uri(), svg=svg(DRAWINGS[name])))
    command = [
        *(browser, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars"),
        *("--allow-file-access-from-files", "--virtual-time-budget=2000"),
        *(f"--window-size={WIDTH},{HEIGHT}", f"--screenshot={picture}", page.as_uri()),
    ]
    subprocess.run(command, check=True, capture_output=True, timeout=60)  # noqa: S603
    output = io.BytesIO()
    with Image.open(picture) as image:
        if image.size != (WIDTH, HEIGHT):
            raise SystemExit(f"{name}: {image.size} instead of {(WIDTH, HEIGHT)}")
        image.convert("RGB").save(output, "WEBP", quality=88, method=6)
    return output.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", help="the path of Chromium or Chrome")
    parser.add_argument("names", nargs="*", help="only these images, instead of all of them")
    options = parser.parse_args()
    unknown = set(options.names) - DRAWINGS.keys()
    if unknown:
        raise SystemExit(f"No drawing for {', '.join(sorted(unknown))}: add it to drawings.py")
    IMAGES.mkdir(parents=True, exist_ok=True)
    # The browser does the work, in its own processes.
    with ThreadPoolExecutor(max_workers=4) as threads:
        list(threads.map(lambda name: draw(options.browser, name), options.names or DRAWINGS))


if __name__ == "__main__":
    main()
