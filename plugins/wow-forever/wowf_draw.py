"""Drawing kit for the WoW: Forever screens: palette, primitives and bars.

Everything draws onto a plain PIL RGB image with Pillow's C routines (paste,
polygon, resize) rather than per-pixel Python, because a Pi redraws animated
screens many times a second. The primitives follow the Fantasy Blitz kit.

LED rules this module encodes:

* Black is the canvas -- an unlit LED. Large fills stay at 35% brightness or
  less; full brightness is for edges, numbers and text.
* Dark colours are lifted (:func:`lift`) until their strongest channel
  reaches ~150, or deep blue disappears on a panel.
* Text over a gradient or a burst gets a black outline.
"""

import math
import random
from typing import Dict, Optional, Sequence, Tuple

from PIL import Image, ImageChops, ImageDraw

import wowf_font as font

RGB = Tuple[int, int, int]

BLACK: RGB = (0, 0, 0)
INK: RGB = (10, 6, 2)
WHITE: RGB = (236, 240, 248)
GRAY: RGB = (126, 134, 150)
DIM: RGB = (58, 64, 78)
SHADOW: RGB = (22, 26, 36)
GOLD: RGB = (255, 194, 40)
GOLD_HI: RGB = (255, 238, 170)
SILVER: RGB = (196, 205, 218)
COPPER: RGB = (214, 120, 60)
RED: RGB = (255, 50, 70)
ORANGE: RGB = (255, 146, 40)
YELLOW: RGB = (255, 214, 60)
GREEN: RGB = (70, 240, 126)
ICE: RGB = (120, 210, 255)
XP_PURPLE: RGB = (170, 60, 220)
RESTED_BLUE: RGB = (40, 120, 255)
LEGACY: RGB = (120, 230, 220)

#: Faction colours: (bright, dark) -- the dark one is the background wash.
FACTION_COLORS: Dict[str, Tuple[RGB, RGB]] = {
    "horde": ((230, 40, 40), (70, 8, 10)),
    "alliance": ((60, 130, 255), (8, 22, 72)),
    "neutral": ((200, 180, 120), (40, 36, 24)),
}

#: Class colours, the familiar in-game ones, lifted where a panel needs it.
CLASS_COLORS: Dict[str, RGB] = {
    "warrior": (198, 155, 109),
    "paladin": (244, 140, 186),
    "hunter": (170, 211, 114),
    "rogue": (255, 244, 104),
    "priest": (240, 240, 240),
    "shaman": (30, 130, 235),
    "mage": (63, 199, 235),
    "warlock": (135, 136, 238),
    "druid": (255, 124, 10),
    "deathknight": (196, 30, 58),
    "monk": (0, 255, 150),
    "demonhunter": (163, 48, 201),
    "evoker": (51, 147, 127),
}

#: Item quality colours, for the gear screen.
QUALITY_COLORS: Dict[str, RGB] = {
    "poor": (157, 157, 157), "common": (240, 240, 240), "uncommon": (30, 255, 0),
    "rare": (0, 112, 221), "epic": (163, 53, 238), "legendary": (255, 128, 0),
}

#: Reputation standing colours, Hated (0) to Exalted (7).
STANDING_COLORS: Sequence[RGB] = (
    (204, 34, 34), (255, 60, 40), (238, 102, 34), (230, 200, 60),
    (40, 200, 60), (40, 210, 140), (40, 200, 220), (180, 120, 255),
)


def class_color(slug: Optional[str]) -> RGB:
    """The WoW class colour, lifted so dark ones (warlock, priest) stay visible on LEDs."""
    return lift(CLASS_COLORS.get(str(slug or "").lower(), GRAY), 140)


def faction_colors(slug: Optional[str]) -> Tuple[RGB, RGB]:
    """``(bright, dark)`` colours for a faction."""
    return FACTION_COLORS.get(str(slug or "").lower(), FACTION_COLORS["neutral"])


def standing_color(tier: int) -> RGB:
    """Bar colour for a reputation standing tier (0 hated ... 7 exalted)."""
    return STANDING_COLORS[max(0, min(len(STANDING_COLORS) - 1, int(tier)))]


# ----------------------------------------------------------------------
# colour
# ----------------------------------------------------------------------

def mix(a: Sequence[float], b: Sequence[float], t: float) -> RGB:
    """Blend two colours: ``t=0`` is ``a``, ``t=1`` is ``b``."""
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))  # type: ignore[return-value]


def scale(c: Sequence[float], k: float) -> RGB:
    """Darken (``k<1``) or brighten (``k>1``) a colour, clamped to 0-255."""
    return tuple(int(max(0, min(255, round(v * k)))) for v in c[:3])  # type: ignore[return-value]


def lift(c: Sequence[float], minimum: int = 150) -> RGB:
    """Brighten a colour until its strongest channel reaches ``minimum``."""
    top = max(c[:3])
    if top >= minimum:
        return tuple(int(v) for v in c[:3])  # type: ignore[return-value]
    if top == 0:
        return (minimum, minimum, minimum)
    k = minimum / float(top)
    return tuple(int(min(255, round(v * k))) for v in c[:3])  # type: ignore[return-value]


def luminance(c: Sequence[float]) -> float:
    """Perceived brightness of a colour (0-255)."""
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


# ----------------------------------------------------------------------
# primitives
# ----------------------------------------------------------------------

def rect(img: Image.Image, x: int, y: int, w: int, h: int, color: Sequence[int], alpha: float = 1.0) -> None:
    """Fill a rectangle, optionally blended with what's underneath (``alpha``)."""
    if w <= 0 or h <= 0 or alpha <= 0:
        return
    box = (int(x), int(y), int(x + w), int(y + h))
    if alpha >= 1.0:
        img.paste(tuple(int(c) for c in color[:3]), box)
    else:
        img.paste(tuple(int(c) for c in color[:3]), box, Image.new("L", (int(w), int(h)), int(255 * alpha)))


def frame(img: Image.Image, x: int, y: int, w: int, h: int, color: Sequence[int]) -> None:
    """A one-pixel rectangle outline."""
    if w <= 0 or h <= 0:
        return
    ImageDraw.Draw(img).rectangle([x, y, x + w - 1, y + h - 1], outline=tuple(color[:3]))


def hline(img: Image.Image, x: int, y: int, w: int, color: Sequence[int]) -> None:
    """A one-pixel horizontal line."""
    rect(img, x, y, w, 1, color)


def hgrad(img: Image.Image, x: int, y: int, w: int, h: int, c1: Sequence[int], c2: Sequence[int]) -> None:
    """Fill a rectangle with a left-to-right gradient."""
    if w <= 0 or h <= 0:
        return
    strip = Image.new("RGB", (w, 1))
    strip.putdata([mix(c1, c2, i / max(1, w - 1)) for i in range(w)])
    img.paste(strip.resize((w, h), Image.NEAREST), (x, y))


def vgrad(img: Image.Image, x: int, y: int, w: int, h: int, c1: Sequence[int], c2: Sequence[int]) -> None:
    """Fill a rectangle with a top-to-bottom gradient."""
    if w <= 0 or h <= 0:
        return
    strip = Image.new("RGB", (1, h))
    strip.putdata([mix(c1, c2, j / max(1, h - 1)) for j in range(h)])
    img.paste(strip.resize((w, h), Image.NEAREST), (x, y))


def ellipse(img: Image.Image, cx: float, cy: float, rx: float, ry: float,
            color: Sequence[int], alpha: float = 1.0) -> None:
    """Fill an ellipse centred on ``(cx, cy)``, optionally blended."""
    if rx <= 0 or ry <= 0:
        return
    box = [cx - rx, cy - ry, cx + rx, cy + ry]
    if alpha >= 1.0:
        ImageDraw.Draw(img).ellipse(box, fill=tuple(color[:3]))
        return
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=int(255 * alpha))
    img.paste(tuple(color[:3]), (0, 0), mask)


def text(img: Image.Image, s: object, x: int, y: int, color, scale_: int = 1,
         align: str = "left", outline: Optional[RGB] = None) -> int:
    """Draw text in the small 3x5 bitmap font; returns its width."""
    return font.draw_text(img, s, x, y, color, scale_, align, outline)


def shimmer(img: Image.Image, x: int, y: int, w: int, h: int, pos: float,
            band: float = 5.0, amount: float = 0.35) -> None:
    """A diagonal foil sweep that brightens only already-lit pixels."""
    if w <= 0 or h <= 0 or amount <= 0:
        return
    region = img.crop((x, y, x + w, y + h))
    lit = region.convert("L").point(lambda p: 255 if p > 60 else 0)
    band_mask = Image.new("L", (w, h), 0)
    p = pos - x
    slope = 0.7 * h
    ImageDraw.Draw(band_mask).polygon(
        [(p - band, 0), (p + band, 0), (p + band - slope, h), (p - band - slope, h)],
        fill=int(255 * max(0.0, min(1.0, amount))))
    img.paste(WHITE, (x, y), ImageChops.multiply(lit, band_mask))


# ----------------------------------------------------------------------
# bars
# ----------------------------------------------------------------------

def _bar_column(img: Image.Image, x: int, y: int, h: int, color: RGB) -> None:
    """One column of a bar with a lighter top pixel (a little bevel)."""
    rect(img, x, y, 1, h, color)
    if h >= 3:
        rect(img, x, y, 1, 1, mix(color, WHITE, 0.35))
        rect(img, x, y + h - 1, 1, 1, scale(color, 0.65))


def xp_bar(img: Image.Image, x: int, y: int, w: int, h: int, xp: float, rested: float,
           progress: float = 1.0, rested_progress: float = 1.0, ticks: int = 0) -> None:
    """The in-game experience bar: purple earned XP, then blue rested XP ahead of it.

    ``xp`` and ``rested`` are fractions of the level (rested may run past the
    end of the bar, where it is clipped). ``progress`` animates the XP fill,
    ``rested_progress`` the rested section, so a screen can fill one then the
    other. ``ticks`` draws the in-game bubble dividers.
    """
    if w <= 2 or h <= 0:
        return
    rect(img, x, y, w, h, SHADOW)
    xp = max(0.0, min(1.0, xp))
    rested = max(0.0, rested)
    fill = int(round(xp * w * max(0.0, min(1.0, progress))))
    end = min(w, int(round(xp * w + rested * w * max(0.0, min(1.0, rested_progress)))))
    for i in range(fill):
        _bar_column(img, x + i, y, h, mix(XP_PURPLE, (220, 120, 255), i / max(1, w)))
    if progress >= 1.0:
        for i in range(fill, end):
            _bar_column(img, x + i, y, h, scale(RESTED_BLUE, 0.75))
        if end > fill and end < w:
            rect(img, x + end - 1, y, 1, h, ICE)
    if ticks and w >= ticks * 3:
        for k in range(1, ticks):
            tx = x + int(round(k * w / ticks))
            rect(img, tx, y, 1, max(1, h - 1), BLACK)


def meter(img: Image.Image, x: int, y: int, w: int, h: int, frac: float, c1: RGB, c2: RGB,
          progress: float = 1.0, marker: Optional[float] = None) -> None:
    """A plain gradient meter on a dim track, with an optional white marker."""
    if w <= 0 or h <= 0:
        return
    rect(img, x, y, w, h, scale(c1, 0.16))
    fill = int(round(w * max(0.0, min(1.0, frac)) * max(0.0, min(1.0, progress))))
    if fill > 0:
        hgrad(img, x, y, fill, h, c1, c2)
        if h >= 3:
            hline(img, x, y, fill, mix(c2, WHITE, 0.35))
    if marker is not None and 0.0 <= marker <= 1.0:
        mx = x + min(w - 1, int(round(marker * (w - 1))))
        rect(img, mx, max(0, y - 1), 1, h + 2, WHITE)


def pips(img: Image.Image, x: int, y: int, count: int, filled: int, size: int, gap: int,
         on: RGB, off: RGB = DIM, special: Sequence[int] = (), special_color: RGB = LEGACY) -> int:
    """A row of square pips (Field of Honor weeks); returns the width used."""
    for i in range(count):
        color = on if i < filled else off
        if (i + 1) in special:
            color = special_color if i < filled else scale(special_color, 0.35)
        rect(img, x + i * (size + gap), y, size, size, color)
    return count * (size + gap) - gap if count else 0


# ----------------------------------------------------------------------
# effects
# ----------------------------------------------------------------------

def rays(img: Image.Image, x: int, y: int, w: int, h: int, cx: float, cy: float,
         rotation: float, c1: RGB, c2: RGB, spokes: int = 16) -> None:
    """A dim spinning sunburst behind a celebration, fading to black at the edges."""
    if w <= 0 or h <= 0:
        return
    burst = Image.new("RGB", (w, h), scale(c2, 0.15))
    draw = ImageDraw.Draw(burst)
    radius = math.hypot(w, h) * 1.2
    step = 2 * math.pi / spokes
    color = scale(c1, 0.3)
    for i in range(0, spokes, 2):
        a0 = rotation + i * step
        a1 = a0 + step
        draw.polygon([(cx - x, cy - y),
                      (cx - x + radius * math.cos(a0) / 0.6, cy - y + radius * math.sin(a0)),
                      (cx - x + radius * math.cos(a1) / 0.6, cy - y + radius * math.sin(a1))],
                     fill=color)
    vignette = Image.radial_gradient("L").resize((w, h))
    burst.paste(BLACK, (0, 0), vignette.point(lambda p: int(min(255, p * 1.3))))
    img.paste(burst, (x, y))


def confetti(img: Image.Image, x: int, y: int, w: int, h: int, t: float,
             colors: Sequence[RGB], count: int = 18, seed: int = 11) -> None:
    """Falling 1-2 px flakes. At most 22: more reads as dead pixels."""
    # Seeded so a frame is reproducible (goldens); decoration, not security.
    rng = random.Random(seed)  # nosec B311
    count = min(22, count)
    for i in range(count):
        x0 = rng.random() * w
        speed = 9 + rng.random() * 14
        phase = rng.random() * (h + 8)
        size = 2 if rng.random() < 0.4 else 1
        yy = ((phase + t * speed) % (h + 8)) - 6
        xx = x0 + math.sin(t * 2 + i) * 3
        rect(img, x + int(round(xx)), y + int(round(yy)), size, size, colors[i % len(colors)])


def sparkles(img: Image.Image, x: int, y: int, w: int, h: int, t: float, color: RGB,
             count: int = 6, seed: int = 5) -> None:
    """Twinkling plus-shaped glints that fade in and out on their own clocks."""
    rng = random.Random(seed)  # nosec B311 - decoration
    for i in range(count):
        sx = x + int(rng.random() * max(1, w - 2)) + 1
        sy = y + int(rng.random() * max(1, h - 2)) + 1
        period = 1.2 + rng.random() * 1.4
        k = 0.5 + 0.5 * math.sin((t / period + rng.random()) * 2 * math.pi)
        if k < 0.35:
            continue
        c = scale(color, k)
        rect(img, sx, sy, 1, 1, mix(c, WHITE, 0.5))
        if k > 0.7:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                rect(img, sx + dx, sy + dy, 1, 1, scale(c, 0.6))


def embers(img: Image.Image, x: int, y: int, w: int, h: int, t: float, color: RGB,
           count: int = 10, seed: int = 3) -> None:
    """Slow rising sparks -- the faction banner's background life."""
    rng = random.Random(seed)  # nosec B311 - decoration
    for _ in range(count):
        x0 = rng.random() * w
        speed = 3 + rng.random() * 5
        phase = rng.random() * (h + 4)
        yy = h - ((phase + t * speed) % (h + 4))
        k = max(0.0, min(1.0, yy / max(1, h)))
        rect(img, x + int(x0), y + int(yy), 1, 1, scale(color, 0.25 + 0.6 * k))
