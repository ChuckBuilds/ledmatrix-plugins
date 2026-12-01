"""Proportional text for the WoW: Forever screens.

Fonts (from :mod:`wowf_glyphs`), by cap height:

* ``small`` (5x8): 6 px caps, mixed case, 1 px descenders -- names and rows
  on 32-row panels.
* ``body`` (6x10): 7 px caps, 2 px descenders.
* ``bold`` (6x13B): 9 px bold caps -- names on 64-row panels.
* ``num`` (7x13B digits): 9 px bold numerals.
* ``big`` (9x15B digits): 10 px wide bold numerals.

``y`` is always the top of the capitals, so layouts line up on cap height;
descenders hang below ``y + cap(font)``. Colour may be an RGB tuple or a
function ``(row, cap_height) -> RGB`` for gradients. ``outline`` draws a
1 px ring (for text over art), ``shadow`` a 1 px drop shadow down-right.
"""

from functools import lru_cache
from typing import Callable, Optional, Sequence, Tuple, Union

from PIL import Image

from wowf_glyphs import FONTS

RGB = Tuple[int, int, int]
ColorSpec = Union[Sequence[int], Callable[[int, int], RGB]]

_FALLBACK = "?"


def _font(name: str) -> dict:
    """The named font's data (falls back to ``small``)."""
    return FONTS.get(name) or FONTS["small"]


def cap(font: str = "small") -> int:
    """Capital-letter height of a font in pixels."""
    return _font(font)["cap"]


def descent(font: str = "small") -> int:
    """Pixels below the baseline (for g, p, y)."""
    f = _font(font)
    return f["height"] - f["baseline"]


def _clean(text: object, font: str) -> str:
    """``text`` with characters the font lacks replaced (accents stripped, then ``?``)."""
    s = str(text if text is not None else "")
    glyphs = _font(font)["glyphs"]
    if any(c not in glyphs for c in s):
        has_lower = "a" in glyphs
        s = "".join(c if c in glyphs else (c.upper() if c.upper() in glyphs else
                                           (c.lower() if has_lower and c.lower() in glyphs else
                                            _ascii(c))) for c in s)
    return s


def _ascii(c: str) -> str:
    """Common typographic characters -> plain ASCII (curly quotes, dashes, accents)."""
    table = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-",
             "é": "e", "è": "e", "á": "a", "à": "a", "ö": "o", "ü": "u",
             "ä": "a", "ñ": "n", "ç": "c", "ï": "i", "î": "i", "ô": "o"}
    return table.get(c, " " if c.isspace() else _FALLBACK)


def width(text: object, font: str = "small", spacing: int = 1) -> int:
    """Pixel width of ``text`` in ``font``."""
    s = _clean(text, font)
    glyphs = _font(font)["glyphs"]
    if not s:
        return 0
    return sum((glyphs.get(c) or glyphs[_FALLBACK])[0] for c in s) + spacing * (len(s) - 1)


@lru_cache(maxsize=1024)
def _mask(text: str, font: str, spacing: int) -> Optional[Image.Image]:
    """A 1-bit mask of ``text`` (cached), or None for empty text."""
    f = _font(font)
    glyphs = f["glyphs"]
    w = width(text, font, spacing)
    if w <= 0:
        return None
    h = f["height"]
    m = Image.new("L", (w, h), 0)
    px = m.load()
    x = 0
    for c in text:
        gw, rows = glyphs.get(c) or glyphs[_FALLBACK]
        for j, bits in enumerate(rows):
            if not bits:
                continue
            for i in range(gw):
                if bits >> (gw - 1 - i) & 1:
                    px[x + i, j] = 255
        x += gw + spacing
    return m


def _fill(size: Tuple[int, int], color: ColorSpec, top: int, capn: int) -> Image.Image:
    """The colour fill behind a text mask: flat, or a per-row function (gradients, metal)."""
    if callable(color):
        strip = Image.new("RGB", (1, size[1]))
        strip.putdata([tuple(int(v) for v in color(max(0, j - top), capn))[:3] for j in range(size[1])])
        return strip.resize(size, Image.NEAREST)
    return Image.new("RGB", size, tuple(int(v) for v in color[:3]))


def draw(img: Image.Image, text: object, x: int, y: int, color: ColorSpec, font: str = "small",
         align: str = "left", outline: Optional[Sequence[int]] = None, shadow: Optional[Sequence[int]] = None,
         spacing: int = 1) -> int:
    """Draw ``text`` with its capitals' top at ``y``; returns the width."""
    s = _clean(text, font)
    m = _mask(s, font, spacing)
    if m is None:
        return 0
    f = _font(font)
    top = f["baseline"] - f["cap"]
    w = m.width
    left = int(x) - (w // 2 if align == "center" else (w if align == "right" else 0))
    oy = int(y) - top
    if outline is not None:
        ring = Image.new("L", (w + 2, m.height + 2), 0)
        for dx in (0, 1, 2):
            for dy in (0, 1, 2):
                if dx != 1 or dy != 1:
                    ring.paste(255, (dx, dy), m)
        img.paste(tuple(int(v) for v in outline[:3]), (left - 1, oy - 1), ring)
    if shadow is not None:
        img.paste(tuple(int(v) for v in shadow[:3]), (left + 1, oy + 1), m)
    img.paste(_fill(m.size, color, top, f["cap"]), (left, oy), m)
    return w


def mask(text: object, font: str = "small", spacing: int = 1) -> Optional[Image.Image]:
    """The text's coverage mask, cap top at row ``baseline - cap``."""
    return _mask(_clean(text, font), font, spacing)


def fit(text: object, max_w: int, font: str = "small") -> str:
    """``text`` cut at a letter so it fits ``max_w`` (no ellipsis: an LED has no room)."""
    s = _clean(text, font)
    if width(s, font) <= max_w:
        return s
    while s and width(s, font) > max_w:
        s = s[:-1]
    return s.rstrip()


def gradient(top: RGB, bottom: RGB) -> Callable[[int, int], RGB]:
    """A top-to-bottom text colour from ``top`` to ``bottom``."""
    def fn(row: int, h: int) -> RGB:
        t = max(0.0, min(1.0, row / float(max(1, h - 1))))
        return tuple(int(round(top[i] + (bottom[i] - top[i]) * t)) for i in range(3))  # type: ignore[return-value]
    return fn


def metal(base: RGB) -> Callable[[int, int], RGB]:
    """Bright top, base in the middle, darker foot -- polished numerals."""
    hi = tuple(min(255, int(v + (255 - v) * 0.6)) for v in base)
    lo = tuple(int(v * 0.68) for v in base)

    def fn(row: int, h: int) -> RGB:
        t = row / float(max(1, h - 1))
        if t < 0.3:
            k = t / 0.3
            return tuple(int(hi[i] + (base[i] - hi[i]) * k) for i in range(3))  # type: ignore[return-value]
        k = (t - 0.3) / 0.7
        return tuple(int(base[i] + (lo[i] - base[i]) * k) for i in range(3))  # type: ignore[return-value]
    return fn
