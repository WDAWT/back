"""The shapes of the default images, in SVG. Each one is 800 x 600 pixels.

They follow the pictures of the mockups: the same containers, light and shadow.
"""

from collections.abc import Callable
from dataclasses import dataclass
from html import escape

WIDTH, HEIGHT = 800, 600
FLOOR = 436
WHITE = "#f6f5f8"
INK = "#1c1e26"


@dataclass(frozen=True)
class Drawing:
    """What one image shows. Every colour is hexadecimal."""

    container: str
    # Written on the label, short enough to be read on a picture of 32 pixels.
    text: str
    body: str
    # Of the background, in degrees: 25 is red, 85 yellow, 150 green, 260 blue and 330 pink.
    hue: int
    # White, with a little of the background, unless it has its own colour. The text is then white.
    label: str = ""
    # The colour of the container by default, or that of the label when the container is white.
    ink: str = ""
    cap: str = ""
    # Under the text, much smaller.
    small: str = ""
    # What lies beside it: "capsule", "softgel", "tablet" or nothing.
    pill: str = ""
    pill_color: str = ""
    # How strong the background is: 0 is grey.
    tone: float = 0.046

    @property
    def main(self) -> str:
        return self.label if self.label and self.body == WHITE else self.body

    @property
    def paper(self) -> str:
        return self.label or f"oklch(.965 {min(0.008, self.tone):.3f} {self.hue})"


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float

    @property
    def middle(self) -> tuple[float, float]:
        return self.x + self.width / 2, self.y + self.height / 2


def svg(drawing: Drawing) -> str:
    parts = [_background(drawing), CONTAINERS[drawing.container](drawing), _pills(drawing)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}"'
        f' viewBox="0 0 {WIDTH} {HEIGHT}">{_DEFINITIONS}{"".join(parts)}</svg>'
    )


# Measured on the pictures of the mockups, from the left edge of a container to the right one.
_GLOSS = ((0.12, 0), (0.17, 0.12), (0.22, 0.31), (0.3, 0.19), (0.4, 0.07), (0.55, 0))
_SHADE = (
    *((0, 0.28), (0.05, 0.15), (0.1, 0.06), (0.14, 0)),
    *((0.62, 0), (0.75, 0.06), (0.85, 0.11), (0.93, 0.19), (1, 0.3)),
)


def _gradient(name: str, color: str, stops: tuple[tuple[float, float], ...]) -> str:
    inside = "".join(
        f'<stop offset="{offset}" stop-color="{color}" stop-opacity="{opacity}"/>'
        for offset, opacity in stops
    )
    return f'<linearGradient id="{name}">{inside}</linearGradient>'


_DEFINITIONS = (
    "<defs>"
    + _gradient("gloss", "#fff", _GLOSS)
    + _gradient("shade", "#000", _SHADE)
    + '<filter id="soft" x="-50%" y="-100%" width="200%" height="300%">'
    '<feGaussianBlur stdDeviation="17"/></filter>'
    '<filter id="near" x="-50%" y="-100%" width="200%" height="300%">'
    '<feGaussianBlur stdDeviation="6"/></filter>'
    "</defs>"
)


def _background(drawing: Drawing) -> str:
    top, bottom, floor = (
        f"oklch({lightness} {drawing.tone * strength:.4f} {drawing.hue})"
        for lightness, strength in ((0.908, 0.62), (0.885, 0.78), (0.829, 1))
    )
    return (
        '<linearGradient id="wall" x2="0" y2="1">'
        f'<stop stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>'
        f'<rect width="{WIDTH}" height="{FLOOR}" fill="url(#wall)"/>'
        f'<rect y="{FLOOR}" width="{WIDTH}" height="{HEIGHT - FLOOR}" fill="{floor}"/>'
    )


def _shadow(box: Box) -> str:
    """Falls to the right, like the light that comes from the left."""
    bottom = box.y + box.height
    return (
        f'<rect x="{box.x + 26}" y="{bottom - 34}" width="{box.width + 18}" height="50" rx="24"'
        ' fill="#2a2a4a" opacity=".3" filter="url(#soft)"/>'
        f'<rect x="{box.x + 12}" y="{bottom - 14}" width="{box.width - 22}" height="20" rx="10"'
        ' fill="#22223c" opacity=".42" filter="url(#near)"/>'
    )


def _lit(shape: str, color: str) -> str:
    """A shape with its colour, then the reflection and the dark edges."""
    return "".join(shape.format(fill=fill) for fill in (color, "url(#shade)", "url(#gloss)"))


def _rect(box: Box, radius: float = 0) -> str:
    return (
        f'<rect x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}" rx="{radius}"'
        ' fill="{fill}"/>'
    )


def _cap(box: Box, color: str, radius: float = 14, gap: float = 12) -> str:
    dark = f"oklch(from {color} calc(l * .8) c h)"
    ribs = "".join(
        f'<rect x="{box.x + gap * step - 4:.1f}" y="{box.y + 10}" width="2.4"'
        f' height="{box.height - 20}" fill="{dark}" opacity=".75"/>'
        for step in range(1, int(box.width / gap) + 1)
    )
    shape = _rect(box, radius)
    return (
        shape.format(fill=color)
        + ribs
        + "".join(shape.format(fill=light) for light in ("url(#shade)", "url(#gloss)"))
    )


def _text(drawing: Drawing, box: Box, *, largest: float) -> str:
    """In the middle of the label, as large as it fits."""
    if not drawing.text:
        return ""
    x, y = box.middle
    ink = drawing.ink or ("#fff" if drawing.label or drawing.container == "tube" else drawing.body)
    # Figtree in bold: a letter is a little wider than half of its height.
    letters = sum(_width(letter) for letter in drawing.text)
    size = min(largest, box.width * 0.76 / letters)
    if drawing.small:
        size = min(size, box.height * 0.5)
        small = min(size * 0.42, (box.width * 0.6) / sum(_width(each) for each in drawing.small))
        return _line(drawing.text, x, y + size * 0.14, size, ink) + _line(
            drawing.small, x, y + size * 0.14 + small * 1.35, small, ink
        )
    return _line(drawing.text, x, y + size * 0.355, size, ink)


def _line(text: str, x: float, y: float, size: float, ink: str) -> str:
    return (
        f'<text x="{x}" y="{y:.1f}" font-size="{size:.1f}" fill="{ink}" text-anchor="middle"'
        f' letter-spacing="{-0.03 * size:.2f}">{escape(text)}</text>'
    )


def _width(letter: str) -> float:
    """For one pixel of height, more or less."""
    if letter in "MWmwΩ":
        return 0.86
    if letter in "Iil1jtfr-.":
        return 0.36
    return 0.64 if letter.isupper() or letter.isdigit() else 0.55


def _flask(drawing: Drawing) -> str:
    """A pill bottle with a wide label."""
    body, label = Box(208, 170, 302, 335), Box(208, 253, 302, 188)
    return (
        _shadow(body)
        + _lit(_rect(body, 44), drawing.body)
        + _lit(_rect(label), drawing.paper)
        + _cap(Box(226, 90, 266, 90), drawing.cap or drawing.main)
        + _text(drawing, label, largest=130)
    )


def _jar(drawing: Drawing) -> str:
    """A large tub of powder."""
    body, label = Box(203, 180, 384, 330), Box(203, 251, 384, 175)
    return (
        _shadow(body)
        + _lit(_rect(body, 28), drawing.body)
        + _lit(_rect(label), drawing.paper)
        + _cap(Box(192, 100, 406, 92), drawing.cap or drawing.main)
        + _text(drawing, label, largest=112)
    )


def _tube(drawing: Drawing) -> str:
    """A thin tube of tablets, written on its body."""
    body = Box(282, 100, 149, 405)
    return (
        _shadow(body)
        + _lit(_rect(body, 18), drawing.body)
        + _cap(Box(277, 36, 159, 74), drawing.cap or WHITE)
        + _text(drawing, Box(282, 200, 149, 172), largest=98)
    )


def _dropper(drawing: Drawing) -> str:
    body, label = Box(282, 180, 226, 333), Box(282, 315, 226, 144)
    glass = (
        '<path d="M356 176h77v38c0 8 75 14 75 56v209a34 34 0 0 1-34 34H316a34 34 0 0 1-34-34V270'
        'c0-42 74-48 74-56z" fill="{fill}"/>'
    )
    cap = drawing.cap or "#1c1d26"
    bulb = '<path d="M366 114V41a28.500 28.500 0 0 1 57 0v73z" fill="{fill}"/>'
    return (
        _shadow(body)
        + _lit(glass, drawing.body)
        + _lit(_rect(label), drawing.paper)
        + _lit(bulb, f"oklch(from {cap} calc(l + .05) c h)")
        + _cap(Box(343, 110, 103, 72), cap, gap=9)
        + _text(drawing, label, largest=100)
    )


def _bag(drawing: Drawing) -> str:
    """A pouch of powder that stands up."""
    pouch = (
        '<path d="M241 54H549C552 170 571 300 570 400 570 440 568 470 567 489 460 515 330 515 223'
        ' 489 222 470 220 440 220 400 219 300 238 170 241 54Z" fill="{fill}"/>'
    )
    top = '<path d="M241 54H549L551.500 98H239Z" fill="#000" opacity=".2"/>'
    label = '<path d="M228 246Q395 228 562 246V398Q395 415 228 398Z" fill="{fill}"/>'
    return (
        _shadow(Box(228, 180, 330, 325))
        + _lit(pouch, drawing.body)
        + top
        + '<rect x="240" y="110" width="310" height="3.500" fill="#fff" opacity=".4"/>'
        + _lit(label, drawing.paper)
        + _text(drawing, Box(248, 240, 294, 166), largest=100)
    )


def _stick(drawing: Drawing, turn: float, x: float, y: float) -> str:
    body, label = Box(-47, -190, 94, 380), Box(-47, -75, 94, 164)
    ends = "".join(
        f'<rect x="-47" y="{top}" width="94" height="26" rx="5" fill="#000" opacity=".18"/>'
        for top in (-190, 164)
    )
    return (
        f'<g transform="translate({x + 34} {y + 196}) rotate({turn})">'
        '<rect x="-46" y="-26" width="92" height="30" rx="14" fill="#2a2a4a" opacity=".3"'
        ' filter="url(#soft)"/></g>'
        f'<g transform="translate({x} {y}) rotate({turn})">'
        + _lit(_rect(body, 7), drawing.body)
        + ends
        + _lit(_rect(label), drawing.paper)
        + _text(drawing, label, largest=46)
        + "</g>"
    )


def _sticks(drawing: Drawing) -> str:
    return _stick(drawing, -7, 302, 332) + _stick(drawing, 9, 492, 333)


def _bottle(drawing: Drawing) -> str:
    """A sports bottle, for what is drunk."""
    body, label = Box(272, 176, 206, 334), Box(272, 262, 206, 160)
    shape = (
        '<path d="M300 176H450C470 186 478 204 478 226V476A34 34 0 0 1 444 510H306A34 34 0 0 1 272'
        ' 476V226C272 204 280 186 300 176Z" fill="{fill}"/>'
    )
    cap = drawing.cap or INK
    return (
        _shadow(body)
        + _lit(shape, drawing.body)
        + _lit(_rect(label), drawing.paper)
        + _lit(_rect(Box(350, 40, 50, 40), 10), WHITE)
        + _lit(
            '<path d="M338 74H412L424 112H326Z" fill="{fill}"/>',
            f"oklch(from {cap} calc(l + .06) c h)",
        )
        + _cap(Box(288, 106, 174, 74), cap)
        + _text(drawing, label, largest=104)
    )


CONTAINERS: dict[str, Callable[[Drawing], str]] = {
    "flask": _flask,
    "jar": _jar,
    "tube": _tube,
    "dropper": _dropper,
    "bag": _bag,
    "sticks": _sticks,
    "bottle": _bottle,
}


def _capsule(x: float, y: float, turn: float, color: str, other: str) -> str:
    return (
        f'<rect x="-44" y="-14" width="94" height="42" rx="21" fill="#2a2a4a" opacity=".3"'
        f' filter="url(#near)" transform="translate({x} {y}) rotate({turn})"/>'
        f'<g transform="translate({x} {y}) rotate({turn})">'
        f'<path d="M0-21H26A21 21 0 0 1 26 21H0Z" fill="{other}"/>'
        f'<path d="M0-21H-26A21 21 0 0 0-26 21H0Z" fill="{color}"/>'
        '<rect x="-34" y="-13" width="62" height="6" rx="3" fill="#fff" opacity=".45"/></g>'
    )


def _tablet(x: float, y: float, color: str) -> str:
    dark = f"oklch(from {color} calc(l * .84) c h)"
    return (
        f'<ellipse cx="{x + 5}" cy="{y + 14}" rx="33" ry="15" fill="#2a2a4a" opacity=".32"'
        ' filter="url(#near)"/>'
        f'<path d="M{x - 31} {y}v9a31 15.500 0 0 0 62 0v-9z" fill="{dark}"/>'
        f'<ellipse cx="{x}" cy="{y}" rx="31" ry="15.500" fill="{color}"/>'
        f'<rect x="{x - 19}" y="{y - 1.5}" width="38" height="3" rx="1.500" fill="{dark}"/>'
    )


def _pills(drawing: Drawing) -> str:
    color = drawing.pill_color or drawing.main
    match drawing.pill:
        case "":
            return ""
        case "capsule":
            spots = ((600, 513, -14), (674, 548, 24), (572, 574, 6))
            return "".join(_capsule(*spot, color, "#fafafd") for spot in spots)
        case "softgel":
            light = f"oklch(from {color} calc(l + .07) calc(c * .85) h)"
            spots = ((607, 526, 18), (667, 572, -8))
            return "".join(_capsule(*spot, color, light) for spot in spots)
        case "tablet":
            return "".join(_tablet(*spot, color) for spot in ((602, 515), (674, 551), (579, 574)))
    raise ValueError(f"Unknown pill: {drawing.pill}")
