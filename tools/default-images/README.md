# Default images of the supplements

The site gives an image to a supplement without a photo. Each one is 800 x 600 pixels, in WebP. They follow the pictures of the mockups: the same containers, light, shadow and backgrounds.

## Add one

1. **Draw it.** Add a line to `drawings.py`: a container (`flask`, `jar`, `tube`, `dropper`, `bag`, `sticks` or `bottle`), a short text, a colour and the hue of the background. Then, from the root of the repository, with the path of any Chromium or Chrome:

   ```bash
   uv run python tools/default-images/draw.py /usr/bin/chromium the-new-one
   ```

   Without a name, it draws them all again. To use a picture made elsewhere, save it yourself in `src/adapters/default_images/files`, in the same format.

2. **Name it.** Add it to the catalogue, `src/domain/model/default_image.py`: the same `id`, its French and English names, and the other words that should find it.

3. **Check it.** `uv run pytest tests/unit/test_default_images.py` says if a file is missing, too heavy or in another format, or if one of its words already finds another image.

That is all: the image is there as soon as this version of the API is deployed, and the front end needs no change. The supplements that exist get it too if it suits their name better.

To correct an image, draw it again under the same name. Its address changes by itself, so nobody keeps the former one. Never change an `id`: it is saved with the supplements whose owner chose it.

## Fonts

The labels use [Figtree](https://github.com/erikdkennedy/figtree), the font of the site, under the [SIL Open Font License](figtree-LICENSE.txt). `Ω` is not in it: Liberation Serif draws it, or the serif font of your computer.
