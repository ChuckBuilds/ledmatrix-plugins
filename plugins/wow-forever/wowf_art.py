"""Vector art for the WoW: Forever screens: class emblems, faction crests,
medallions and small icons.

Every piece is drawn here from simple shapes (polygons, circles, arcs) in a
100x100 design space, rendered at 4x and reduced with area averaging, so it
comes out anti-aliased and crisp at any size: 12 px in a list row, 16 px on
a 32-row card, 30+ px on a 64-row card, without pixel-doubling. Results are
cached per size.

All of it is original artwork in a generic fantasy style (crossed swords, a
war hammer, a bow, a dagger, a holy sunburst, a lightning bolt, an arcane
orb, a fel skull, a paw print, two heraldic shields). None of it is traced
from or modelled on Blizzard's artwork.
"""

import base64
import io
import math
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageEnhance

import wowf_draw as d

RGB = Tuple[int, int, int]
Point = Tuple[float, float]

SS = 4  # supersampling factor

# materials
STEEL_HI: RGB = (240, 244, 252)
STEEL: RGB = (178, 188, 204)
STEEL_LO: RGB = (104, 114, 134)
GOLD_HI: RGB = (255, 236, 150)
GOLD: RGB = (238, 178, 40)
GOLD_LO: RGB = (156, 98, 18)
WOOD_HI: RGB = (196, 132, 74)
WOOD: RGB = (140, 86, 42)
WOOD_LO: RGB = (88, 50, 22)
LEATHER: RGB = (96, 58, 40)
BONE_HI: RGB = (250, 244, 222)
BONE: RGB = (214, 204, 172)
BONE_LO: RGB = (140, 130, 104)
RED_HI: RGB = (255, 96, 70)
RED: RGB = (206, 30, 30)
RED_LO: RGB = (110, 12, 14)
BLUE: RGB = (36, 96, 220)
BLUE_LO: RGB = (14, 40, 120)
FEL_HI: RGB = (200, 255, 120)
FEL: RGB = (80, 220, 40)
FEL_LO: RGB = (30, 120, 20)
ARC_HI: RGB = (230, 250, 255)
ARC: RGB = (90, 200, 255)
ARC_LO: RGB = (60, 60, 210)
STORM_HI: RGB = (255, 255, 210)
STORM: RGB = (255, 228, 80)
STORM_GLOW: RGB = (60, 170, 255)
HOLY_HI: RGB = (255, 255, 255)
HOLY: RGB = (255, 240, 170)
NATURE_HI: RGB = (255, 196, 110)
NATURE: RGB = (226, 120, 30)
NATURE_LO: RGB = (130, 62, 14)
LEAF: RGB = (90, 200, 70)


class Pen:
    """Draws in a 100x100 design space onto a supersampled RGBA canvas."""

    def __init__(self, size: int):
        """A transparent canvas drawn at :data:`SS` times ``size``, shrunk in :meth:`finish` for anti-aliasing."""
        self.size = size
        self.px = size * SS
        self.img = Image.new("RGBA", (self.px, self.px), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.img)
        self.k = self.px / 100.0

    def _p(self, pts: Sequence[Point]) -> List[Point]:
        """Scale 100-grid points to canvas pixels."""
        return [(x * self.k, y * self.k) for x, y in pts]

    def poly(self, pts: Sequence[Point], fill: RGB) -> None:
        """Fill a polygon given in 100-grid points."""
        self.draw.polygon(self._p(pts), fill=tuple(fill) + (255,))

    def circle(self, cx: float, cy: float, r: float, fill: RGB) -> None:
        """Fill a circle."""
        self.ellipse(cx - r, cy - r, cx + r, cy + r, fill)

    def ellipse(self, x0: float, y0: float, x1: float, y1: float, fill: RGB) -> None:
        """Fill an ellipse given by its bounding box."""
        self.draw.ellipse([x0 * self.k, y0 * self.k, x1 * self.k, y1 * self.k], fill=tuple(fill) + (255,))

    def ring(self, cx: float, cy: float, r: float, width: float, fill: RGB) -> None:
        """Draw a circle outline ``width`` grid units thick."""
        box = [(cx - r) * self.k, (cy - r) * self.k, (cx + r) * self.k, (cy + r) * self.k]
        self.draw.ellipse(box, outline=tuple(fill) + (255,), width=max(1, int(round(width * self.k))))

    def line(self, a: Point, b: Point, width: float, fill: RGB) -> None:
        """A thick line with round caps."""
        w = max(1.0, width * self.k)
        (x0, y0), (x1, y1) = self._p([a, b])
        self.draw.line([(x0, y0), (x1, y1)], fill=tuple(fill) + (255,), width=int(round(w)))
        r = w / 2.0
        for x, y in ((x0, y0), (x1, y1)):
            self.draw.ellipse([x - r, y - r, x + r, y + r], fill=tuple(fill) + (255,))

    def arc(self, box: Tuple[float, float, float, float], start: float, end: float, width: float,
            fill: RGB) -> None:
        """Draw part of a circle outline, angles in degrees."""
        self.draw.arc([v * self.k for v in box], start, end, fill=tuple(fill) + (255,),
                      width=max(1, int(round(width * self.k))))

    def radial(self, cx: float, cy: float, r: float, inner: RGB, outer: RGB, steps: int = 12) -> None:
        """A disc shaded from ``inner`` at the centre to ``outer`` at the edge."""
        for i in range(steps, 0, -1):
            f = i / float(steps)
            self.circle(cx, cy, r * f, d.mix(inner, outer, f))

    def finish(self, crisp: float = 1.25) -> Image.Image:
        """Shrink to the final size (box filter = anti-aliasing), with a little extra contrast for LEDs."""
        out = self.img.resize((self.size, self.size), Image.BOX)
        if crisp != 1.0:
            r, g, b, a = out.split()
            a = a.point([int(max(0, min(255, (v - 24) * crisp))) for v in range(256)])
            out = Image.merge("RGBA", (r, g, b, a))
        return out


def rot(pts: Sequence[Point], deg: float, cx: float = 50, cy: float = 50) -> List[Point]:
    """Rotate points ``deg`` degrees about ``(cx, cy)`` (art is drawn on a 100x100 grid)."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca) for x, y in pts]


def _rp(p: Point, deg: float, cx: float = 50, cy: float = 50) -> Point:
    """Rotate one point (see :func:`rot`)."""
    return rot([p], deg, cx, cy)[0]


# ----------------------------------------------------------------------
# official icons, downloaded at runtime
# ----------------------------------------------------------------------

#: Blizzard's own class and item icons, as served by the Battle.net Game Data
#: API to the user's own client (see ``BattleNetClient.icon``). They are kept
#: in memory and in the plugin cache on the user's Pi only; nothing official is
#: bundled with the plugin. Keys: ``("class", "mage")``, ``("item", 3732)``.
_OFFICIAL: Dict[Tuple[str, Any], Image.Image] = {}


def set_official(kind: str, ident: Any, data_b64: Optional[str]) -> bool:
    """Register an official icon (base64 image bytes); True when it is new."""
    if not data_b64 or (kind, ident) in _OFFICIAL:
        return False
    try:
        img = Image.open(io.BytesIO(base64.b64decode(data_b64)))
        img.load()
        if img.width < 16 or img.height < 16 or img.width > 512 or img.height > 512:
            return False
        img = img.convert("RGB")
    except Exception:  # noqa: BLE001 - a bad download is ignored
        return False
    # Blizzard icons carry a 1-2 px dark frame baked in: trim it so ours is the only one.
    t = max(1, img.width // 28)
    _OFFICIAL[(kind, ident)] = img.crop((t, t, img.width - t, img.height - t))
    medallion.cache_clear()
    item_icon.cache_clear()
    return True


def has_official(kind: str, ident: Any) -> bool:
    """An official icon for ``(kind, ident)`` has been downloaded this session."""
    return (kind, ident) in _OFFICIAL


def clear_official() -> None:
    """Forget every downloaded icon (the "Official icons" setting was turned off)."""
    _OFFICIAL.clear()
    medallion.cache_clear()
    item_icon.cache_clear()


def _led_fit(img: Image.Image, size: int) -> Image.Image:
    """Shrink a painted icon for an LED panel: area-average, then a little more contrast and colour."""
    out = img.resize((size, size), Image.LANCZOS if size >= 20 else Image.BOX)
    out = ImageEnhance.Contrast(out).enhance(1.12)
    out = ImageEnhance.Color(out).enhance(1.15)
    if size <= 20:
        out = ImageEnhance.Sharpness(out).enhance(1.6)
    return out


def _framed(icon: Image.Image, size: int, rim: RGB) -> Image.Image:
    """A square icon inside a 1 px rim (bevelled light top-left, dark bottom-right)."""
    tile = Image.new("RGBA", (size, size), tuple(d.scale(rim, 0.5)) + (255,))
    inner = size - 2
    tile.paste(_led_fit(icon, inner), (1, 1))
    draw = ImageDraw.Draw(tile)
    hi, lo = d.mix(rim, d.WHITE, 0.35), d.scale(rim, 0.55)
    draw.line([(0, 0), (size - 1, 0)], fill=tuple(hi) + (255,))
    draw.line([(0, 0), (0, size - 1)], fill=tuple(hi) + (255,))
    draw.line([(size - 1, 0), (size - 1, size - 1)], fill=tuple(lo) + (255,))
    draw.line([(0, size - 1), (size - 1, size - 1)], fill=tuple(lo) + (255,))
    return tile


@lru_cache(maxsize=128)
def item_icon(item_id: Any, size: int, rim: Optional[RGB] = None) -> Optional[Image.Image]:
    """The official icon for an item, framed in its quality colour, or None if not downloaded."""
    icon = _OFFICIAL.get(("item", item_id))
    if icon is None:
        return None
    return _framed(icon, max(6, int(size)), rim or (90, 96, 110))


# ----------------------------------------------------------------------
# class emblems (drawn stand-ins, used until the official icon is downloaded)
# ----------------------------------------------------------------------

def _sword(pen: Pen, deg: float, cy: float = 50) -> None:
    """A sword on the 100-grid, rotated ``deg`` about ``(50, cy)`` (warrior emblem, swords icon)."""
    def R(pts: Sequence[Point]) -> List[Point]:
        return rot(pts, deg, 50, cy)
    pen.poly(R([(50, 2), (57.5, 12), (57.5, 64), (42.5, 64), (42.5, 12)]), STEEL_LO)
    pen.poly(R([(50, 2), (50, 64), (42.5, 64), (42.5, 12)]), STEEL_HI)
    pen.poly(R([(50, 6), (54.5, 13), (54.5, 62), (50, 62)]), STEEL)
    pen.poly(R([(28, 63), (72, 63), (75, 70), (25, 70)]), GOLD)
    pen.poly(R([(28, 63), (72, 63), (73, 66), (27, 66)]), GOLD_HI)
    pen.poly(R([(45, 70), (55, 70), (55, 86), (45, 86)]), LEATHER)
    for yy in (73, 78, 83):
        pen.poly(R([(45, yy), (55, yy - 2), (55, yy), (45, yy + 2)]), WOOD_HI)
    c = _rp((50, 92), deg, 50, cy)
    pen.circle(c[0], c[1], 7, GOLD_LO)
    pen.circle(c[0] - 1, c[1] - 1, 5, GOLD)


def emblem_warrior(pen: Pen) -> None:
    """Crossed swords."""
    _sword(pen, -42, 52)
    _sword(pen, 42, 52)


def emblem_paladin(pen: Pen) -> None:
    """A warhammer."""
    deg = -32
    def R(pts: Sequence[Point]) -> List[Point]:
        return rot(pts, deg, 50, 52)
    pen.poly(R([(45, 36), (55, 36), (55, 94), (45, 94)]), WOOD_LO)
    pen.poly(R([(45, 36), (50, 36), (50, 94), (45, 94)]), WOOD_HI)
    pen.poly(R([(43, 82), (57, 82), (57, 90), (43, 90)]), GOLD_LO)
    pen.poly(R([(16, 12), (84, 12), (88, 22), (88, 36), (84, 44), (16, 44), (12, 36), (12, 22)]), GOLD_LO)
    pen.poly(R([(18, 14), (82, 14), (85, 22), (85, 34), (82, 40), (18, 40), (15, 34), (15, 22)]), GOLD)
    pen.poly(R([(18, 14), (82, 14), (85, 22), (15, 22)]), GOLD_HI)
    pen.poly(R([(40, 16), (60, 16), (60, 40), (40, 40)]), STEEL)
    pen.poly(R([(40, 16), (60, 16), (60, 22), (40, 22)]), STEEL_HI)
    c = _rp((50, 28), deg, 50, 52)
    pen.circle(c[0], c[1], 5, HOLY_HI)


def emblem_hunter(pen: Pen) -> None:
    """A drawn bow and arrow."""
    deg = -45
    def R(pts: Sequence[Point]) -> List[Point]:
        return rot(pts, deg)
    # bow limbs: two arcs drawn as thick polylines
    limb = []
    for i in range(0, 21):
        a = math.radians(-80 + i * 8)
        limb.append((50 - 30 * math.cos(a) + 10, 50 + 44 * math.sin(a)))
    limb = R(limb)
    for a, b in zip(limb, limb[1:]):
        pen.line(a, b, 8, WOOD_LO)
    for a, b in zip(limb, limb[1:]):
        pen.line((a[0] - 0.8, a[1] - 0.8), (b[0] - 0.8, b[1] - 0.8), 4, WOOD_HI)
    pen.line(limb[0], limb[-1], 2.2, BONE_HI)
    # arrow
    shaft = R([(18, 50), (84, 50)])
    pen.line(shaft[0], shaft[1], 4, WOOD)
    pen.poly(R([(80, 42), (98, 50), (80, 58)]), STEEL_HI)
    pen.poly(R([(80, 50), (98, 50), (80, 58)]), STEEL_LO)
    pen.poly(R([(12, 42), (26, 42), (30, 50), (16, 50)]), RED)
    pen.poly(R([(12, 58), (26, 58), (30, 50), (16, 50)]), RED_LO)


def emblem_rogue(pen: Pen) -> None:
    """A dagger."""
    deg = 40
    def R(pts: Sequence[Point]) -> List[Point]:
        return rot(pts, deg, 50, 46)
    pen.poly(R([(50, 0), (60, 14), (60, 58), (40, 58), (40, 14)]), STEEL_LO)
    pen.poly(R([(50, 0), (50, 58), (40, 58), (40, 14)]), STEEL_HI)
    pen.poly(R([(50, 8), (56, 16), (56, 56), (50, 56)]), STEEL)
    pen.poly(R([(24, 56), (76, 56), (80, 62), (70, 66), (30, 66), (20, 62)]), STEEL_LO)
    pen.poly(R([(24, 56), (76, 56), (78, 60), (22, 60)]), STEEL_HI)
    pen.poly(R([(44, 66), (56, 66), (56, 84), (44, 84)]), LEATHER)
    for yy in (70, 75, 80):
        pen.poly(R([(44, yy), (56, yy - 2), (56, yy), (44, yy + 2)]), (60, 36, 26))
    c = _rp((50, 90), deg, 50, 46)
    pen.circle(c[0], c[1], 6.5, STEEL_LO)
    pen.circle(c[0] - 1, c[1] - 1, 4.5, STEEL)
    # poison drips from the tip
    tip = _rp((50, 2), deg, 50, 46)
    for (dx, dy, r) in ((-6, 18, 5.5), (2, 32, 4)):
        x, y = tip[0] + dx, tip[1] + dy
        pen.poly([(x, y - r * 2.0), (x + r, y), (x - r, y)], FEL)
        pen.circle(x, y, r, FEL)
        pen.circle(x - r * 0.35, y - r * 0.2, r * 0.35, FEL_HI)


def emblem_priest(pen: Pen) -> None:
    """A radiant sun."""
    for i in range(12):
        long_ray = i % 2 == 0
        a = math.radians(i * 30)
        r1 = 47 if long_ray else 36
        w = 7 if long_ray else 5
        tip = (50 + r1 * math.cos(a), 50 + r1 * math.sin(a))
        l = (50 + w * math.cos(a + math.pi / 2), 50 + w * math.sin(a + math.pi / 2))
        rr = (50 + w * math.cos(a - math.pi / 2), 50 + w * math.sin(a - math.pi / 2))
        pen.poly([l, tip, rr], GOLD if long_ray else GOLD_LO)
    pen.ring(50, 50, 27, 6, GOLD)
    pen.ring(50, 50, 27, 2, GOLD_HI)
    pen.radial(50, 50, 20, HOLY_HI, HOLY)
    pen.poly([(47, 34), (53, 34), (53, 45), (64, 45), (64, 51), (53, 51), (53, 68), (47, 68), (47, 51),
              (36, 51), (36, 45), (47, 45)], GOLD)


def emblem_shaman(pen: Pen) -> None:
    """A lightning bolt."""
    bolt = [(62, 2), (24, 54), (46, 54), (32, 98), (80, 38), (56, 38), (74, 2)]
    cx, cy = 52, 50
    glow = [(cx + (x - cx) * 1.18, cy + (y - cy) * 1.08) for x, y in bolt]
    pen.poly(glow, d.scale(STORM_GLOW, 0.8))
    pen.poly(bolt, STORM)
    pen.poly([(62, 2), (24, 54), (36, 54), (68, 2)], STORM_HI)
    pen.poly([(46, 54), (32, 98), (52, 60)], d.mix(STORM, STORM_HI, 0.5))


def emblem_mage(pen: Pen) -> None:
    """An arcane orb."""
    pen.radial(50, 54, 34, ARC_HI, ARC_LO, 16)
    pen.ring(50, 54, 34, 2.5, d.mix(ARC, ARC_HI, 0.4))
    pen.ellipse(32, 30, 48, 42, (255, 255, 255))
    # swirl
    pen.arc((30, 34, 70, 74), 200, 330, 3.5, ARC_HI)
    pen.arc((38, 42, 62, 66), 20, 160, 3.0, ARC_HI)
    for sx, sy, r in ((84, 14, 9), (14, 20, 6), (86, 84, 6)):
        pen.poly([(sx, sy - r), (sx + r * 0.28, sy - r * 0.28), (sx + r, sy), (sx + r * 0.28, sy + r * 0.28),
                  (sx, sy + r), (sx - r * 0.28, sy + r * 0.28), (sx - r, sy), (sx - r * 0.28, sy - r * 0.28)],
                 ARC_HI)


def emblem_warlock(pen: Pen) -> None:
    # fel flames behind
    """A skull in fel flame."""
    pen.poly([(18, 56), (14, 26), (28, 38), (30, 8), (44, 28), (52, 0), (60, 26), (72, 6), (74, 36), (88, 24),
              (84, 58)], FEL_LO)
    pen.poly([(26, 56), (24, 34), (34, 42), (38, 18), (48, 34), (54, 12), (60, 32), (68, 18), (70, 42),
              (78, 34), (76, 58)], FEL)
    pen.poly([(38, 56), (40, 40), (46, 46), (52, 28), (58, 44), (62, 38), (64, 56)], FEL_HI)
    # skull
    pen.ellipse(24, 30, 76, 78, BONE_LO)
    pen.ellipse(25, 30, 74, 76, BONE)
    pen.ellipse(29, 32, 58, 56, BONE_HI)
    pen.poly([(36, 70), (64, 70), (62, 94), (38, 94)], BONE_LO)
    pen.poly([(37, 70), (63, 70), (61, 92), (39, 92)], BONE)
    for tx in (42, 48, 54):
        pen.poly([(tx + 1.5, 82), (tx + 4.5, 82), (tx + 4.5, 92), (tx + 1.5, 92)], (60, 50, 40))
    pen.ellipse(31, 50, 47, 66, (24, 14, 20))
    pen.ellipse(53, 50, 69, 66, (24, 14, 20))
    pen.circle(40, 58, 4.5, FEL_HI)
    pen.circle(60, 58, 4.5, FEL_HI)
    pen.poly([(50, 64), (46, 74), (54, 74)], (40, 28, 30))


def emblem_druid(pen: Pen) -> None:
    """A paw print."""
    def pad(x0: float, y0: float, x1: float, y1: float) -> None:
        pen.ellipse(x0, y0, x1, y1, NATURE_LO)
        pen.ellipse(x0 + 1, y0, x1 - 1, y1 - 2, NATURE)
        w, h = x1 - x0, y1 - y0
        pen.ellipse(x0 + w * 0.2, y0 + h * 0.12, x0 + w * 0.55, y0 + h * 0.42, NATURE_HI)
    pad(26, 48, 74, 90)
    pen.ellipse(24, 64, 40, 92, NATURE_LO)
    pen.ellipse(60, 64, 76, 92, NATURE_LO)
    pen.ellipse(26, 62, 74, 88, NATURE)
    pen.ellipse(34, 54, 56, 66, NATURE_HI)
    pad(8, 30, 28, 56)
    pad(26, 10, 46, 40)
    pad(54, 10, 74, 40)
    pad(72, 30, 92, 56)
    # a small leaf, the druid's other half
    pen.poly([(78, 70), (96, 62), (94, 80), (80, 86)], LEAF)
    pen.line((80, 84), (94, 64), 1.6, d.scale(LEAF, 0.55))


def emblem_generic(pen: Pen) -> None:
    """A plain shield, for an unknown class."""
    pen.poly([(18, 10), (82, 10), (82, 50), (50, 94), (18, 50)], STEEL_LO)
    pen.poly([(22, 14), (78, 14), (78, 49), (50, 88), (22, 49)], STEEL)
    pen.poly([(22, 14), (50, 14), (50, 88), (22, 49)], STEEL_HI)


EMBLEMS: Dict[str, Callable[[Pen], None]] = {
    "warrior": emblem_warrior, "paladin": emblem_paladin, "hunter": emblem_hunter, "rogue": emblem_rogue,
    "priest": emblem_priest, "shaman": emblem_shaman, "mage": emblem_mage, "warlock": emblem_warlock,
    "druid": emblem_druid,
}


@lru_cache(maxsize=128)
def emblem(cls: Optional[str], size: int) -> Image.Image:
    """The class symbol alone, ``size`` x ``size`` RGBA."""
    pen = Pen(max(4, int(size)))
    EMBLEMS.get(str(cls or "").lower(), emblem_generic)(pen)
    return pen.finish()


@lru_cache(maxsize=128)
def medallion(cls: Optional[str], size: int, gold_rim: bool = False) -> Image.Image:
    """The class emblem: Blizzard's official class icon in a class-coloured (gold at max level) frame.

    Until that icon has been downloaded, a drawn stand-in: the class symbol on a round medallion.
    """
    size = max(8, int(size))
    cc = d.class_color(cls)
    official = _OFFICIAL.get(("class", str(cls or "").lower()))
    if official is not None:
        return _framed(official, size, GOLD if gold_rim else cc)
    pen = Pen(size)
    rim_hi, rim_lo = (GOLD_HI, GOLD_LO) if gold_rim else (d.mix(cc, d.WHITE, 0.55), d.scale(cc, 0.45))
    pen.circle(50, 50, 50, rim_lo)
    pen.circle(50, 49, 48.5, rim_hi)
    pen.circle(50, 50, 46, d.scale(rim_lo, 0.6))
    pen.radial(50, 46, 44, d.scale(cc, 0.42), d.scale(cc, 0.10), 10)
    base = pen.finish(1.0)
    inner = max(4, int(round(size * 0.74)))
    sym = emblem(cls, inner)
    off = (size - inner) // 2
    base.alpha_composite(sym, (off, off))
    return base


# ----------------------------------------------------------------------
# faction crests (original heraldry)
# ----------------------------------------------------------------------

def crest_horde(pen: Pen) -> None:
    """An original spiked shield in red (not Blizzard's Horde emblem)."""
    outline = [(8, 22), (20, 4), (30, 18), (50, 0), (70, 18), (80, 4), (92, 22), (92, 58), (50, 100), (8, 58)]
    pen.poly(outline, (70, 70, 80))
    pen.poly([(14, 24), (21, 13), (30, 24), (50, 9), (70, 24), (79, 13), (86, 24), (86, 56), (50, 92), (14, 56)],
             RED_LO)
    pen.poly([(14, 24), (21, 13), (30, 24), (50, 9), (50, 92), (14, 56)], RED)
    # crossed axes
    for sgn in (-1, 1):
        a, b = (50 - 26 * sgn, 76), (50 + 22 * sgn, 26)
        pen.line(a, b, 5, WOOD_LO)
        hx, hy = b
        pen.poly([(hx, hy), (hx + 16 * sgn, hy - 12), (hx + 22 * sgn, hy + 4), (hx + 10 * sgn, hy + 14)], STEEL)
        pen.poly([(hx, hy), (hx + 16 * sgn, hy - 12), (hx + 19 * sgn, hy - 4)], STEEL_HI)
    pen.circle(50, 52, 7, (40, 40, 48))
    pen.circle(50, 52, 4, RED_HI)


def crest_alliance(pen: Pen) -> None:
    """An original kite shield in blue and gold (not Blizzard's Alliance emblem)."""
    outer = [(10, 6), (90, 6), (92, 14), (92, 52), (50, 100), (8, 52), (8, 14)]
    pen.poly(outer, GOLD_LO)
    pen.poly([(14, 10), (86, 10), (88, 16), (88, 50), (50, 94), (12, 50), (12, 16)], GOLD)
    pen.poly([(18, 15), (82, 15), (83, 19), (83, 49), (50, 87), (17, 49), (17, 19)], BLUE_LO)
    pen.poly([(18, 15), (50, 15), (50, 87), (17, 49), (17, 19)], BLUE)
    # upright sword with wings
    pen.poly([(50, 20), (55, 26), (55, 64), (45, 64), (45, 26)], STEEL)
    pen.poly([(50, 20), (50, 64), (45, 64), (45, 26)], STEEL_HI)
    pen.poly([(32, 62), (68, 62), (68, 68), (32, 68)], GOLD)
    pen.poly([(46, 68), (54, 68), (54, 78), (46, 78)], GOLD_LO)
    pen.circle(50, 81, 4.5, GOLD)
    for sgn in (-1, 1):
        pen.poly([(50 + 8 * sgn, 50), (50 + 30 * sgn, 30), (50 + 32 * sgn, 40), (50 + 26 * sgn, 48),
                  (50 + 28 * sgn, 54), (50 + 10 * sgn, 60)], (236, 240, 248))


@lru_cache(maxsize=32)
def crest(faction: Optional[str], size: int) -> Image.Image:
    """The faction crest at ``size`` px."""
    pen = Pen(max(6, int(size)))
    (crest_alliance if str(faction or "").lower() == "alliance" else crest_horde)(pen)
    return pen.finish()


# ----------------------------------------------------------------------
# small icons
# ----------------------------------------------------------------------

def icon_coin(pen: Pen) -> None:
    """A gold coin (gold amounts)."""
    pen.circle(50, 52, 46, GOLD_LO)
    pen.circle(48, 48, 44, GOLD)
    pen.ring(48, 48, 32, 5, GOLD_LO)
    pen.ellipse(26, 20, 48, 38, GOLD_HI)


def icon_envelope(pen: Pen) -> None:
    """A sealed envelope (mail)."""
    pen.poly([(4, 18), (96, 18), (96, 84), (4, 84)], (200, 170, 110))
    pen.poly([(8, 22), (92, 22), (92, 80), (8, 80)], (250, 236, 200))
    pen.poly([(8, 22), (92, 22), (50, 56)], (220, 196, 150))
    pen.circle(50, 54, 9, RED)
    pen.circle(48, 52, 4, RED_HI)


def icon_anvil(pen: Pen) -> None:
    """An anvil (durability / repairs)."""
    pen.poly([(4, 24), (84, 24), (96, 32), (70, 44), (62, 44), (62, 62), (78, 82), (22, 82), (38, 62), (38, 44),
              (24, 44)], STEEL_LO)
    pen.poly([(4, 24), (84, 24), (94, 30), (6, 30)], STEEL_HI)


def icon_swords(pen: Pen) -> None:
    """Crossed swords (honor)."""
    _sword(pen, -42, 52)
    _sword(pen, 42, 52)


def icon_skull(pen: Pen) -> None:
    """A skull (hardcore ruleset)."""
    pen.ellipse(14, 6, 86, 74, BONE)
    pen.poly([(30, 64), (70, 64), (66, 94), (34, 94)], BONE)
    pen.ellipse(24, 34, 46, 56, (20, 14, 18))
    pen.ellipse(54, 34, 76, 56, (20, 14, 18))
    pen.poly([(50, 56), (44, 68), (56, 68)], (20, 14, 18))


def _star_pts(cx: float, cy: float, r1: float, r2: float, n: int = 5, start: float = -90) -> List[Point]:
    """Points of an ``n``-pointed star with outer radius ``r1`` and inner ``r2``."""
    pts = []
    for i in range(n * 2):
        r = r1 if i % 2 == 0 else r2
        a = math.radians(start + i * 180.0 / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def icon_star(pen: Pen) -> None:
    """A star (Legacy points)."""
    pen.poly(_star_pts(50, 54, 50, 21), (60, 170, 160))
    pen.poly(_star_pts(50, 52, 44, 18), (120, 236, 224))
    pen.poly(_star_pts(46, 46, 18, 8), (220, 255, 250))


def icon_bag(pen: Pen) -> None:
    """A bag (free bag slots)."""
    pen.poly([(30, 14), (70, 14), (62, 30), (38, 30)], WOOD_LO)
    pen.ellipse(10, 26, 90, 98, WOOD_LO)
    pen.ellipse(14, 28, 86, 94, WOOD)
    pen.ellipse(24, 36, 54, 64, WOOD_HI)
    pen.line((34, 30), (66, 30), 6, GOLD)


def icon_book(pen: Pen) -> None:
    """A book (professions)."""
    pen.poly([(12, 10), (84, 10), (84, 92), (12, 92)], (110, 40, 30))
    pen.poly([(18, 14), (80, 14), (80, 86), (18, 86)], (176, 60, 44))
    pen.poly([(84, 18), (92, 22), (92, 96), (20, 96), (16, 92), (84, 92)], (236, 226, 196))
    pen.poly([(34, 30), (64, 30), (64, 40), (34, 40)], GOLD)
    pen.line((28, 14), (28, 86), 4, (110, 40, 30))


def icon_flag(pen: Pen) -> None:
    """A flag (battlegrounds)."""
    pen.line((18, 6), (18, 96), 7, WOOD)
    pen.poly([(22, 10), (90, 18), (70, 34), (90, 52), (22, 48)], (70, 200, 90))
    pen.poly([(22, 10), (90, 18), (70, 28), (22, 26)], (140, 240, 150))


def icon_gem(pen: Pen) -> None:
    """A gem (gear quality)."""
    pen.poly([(26, 12), (74, 12), (96, 36), (50, 94), (4, 36)], (90, 30, 150))
    pen.poly([(28, 16), (72, 16), (90, 36), (50, 86), (10, 36)], (170, 80, 240))
    pen.poly([(28, 16), (50, 16), (40, 36), (10, 36)], (230, 180, 255))
    pen.poly([(40, 36), (60, 36), (50, 86)], (130, 50, 200))


def icon_moon(pen: Pen) -> None:
    """A crescent moon (resting)."""
    pen.circle(46, 54, 40, (120, 190, 255))
    pen.circle(64, 40, 34, (0, 0, 0))
    pen.poly(_star_pts(80, 76, 12, 5, 4, -90), (220, 240, 255))


def icon_flame(pen: Pen) -> None:
    """A flame."""
    pen.poly([(50, 2), (78, 40), (84, 66), (70, 92), (30, 92), (16, 66), (24, 42), (36, 52)], (220, 70, 20))
    pen.poly([(50, 28), (68, 54), (70, 74), (60, 90), (40, 90), (30, 74), (36, 58), (44, 64)], (255, 170, 40))
    pen.poly([(50, 54), (60, 72), (56, 88), (44, 88), (40, 72)], (255, 240, 170))


ICONS: Dict[str, Callable[[Pen], None]] = {
    "coin": icon_coin, "envelope": icon_envelope, "anvil": icon_anvil, "swords": icon_swords, "skull": icon_skull,
    "star": icon_star, "bag": icon_bag, "book": icon_book, "flag": icon_flag, "gem": icon_gem, "moon": icon_moon,
    "flame": icon_flame,
}


@lru_cache(maxsize=128)
def icon(name: str, size: int) -> Image.Image:
    """The named small icon (see ``ICONS``) at ``size`` px."""
    pen = Pen(max(4, int(size)))
    ICONS[name](pen)
    out = pen.finish()
    if name == "moon":  # the black disc only cut the crescent: make it transparent
        px = out.load()
        for j in range(out.height):
            for i in range(out.width):
                r, g, b, a = px[i, j]
                if a and max(r, g, b) < 40:
                    px[i, j] = (0, 0, 0, 0)
    return out


# ----------------------------------------------------------------------
# PvP rank insignia (original designs)
# ----------------------------------------------------------------------

def _metal(rank: int) -> Tuple[RGB, RGB, RGB]:
    """Highlight, mid and shadow tones for a rank badge: bronze, silver or gold."""
    if rank <= 4:
        return (255, 196, 150), (206, 120, 64), (120, 60, 26)
    if rank <= 9:
        return (250, 252, 255), (190, 198, 214), (100, 108, 128)
    return GOLD_HI, GOLD, GOLD_LO


def _chevron(pen: Pen, y: float, hi: RGB, mid: RGB, lo: RGB) -> None:
    """One rank chevron at height ``y`` on the 100-grid."""
    pts = [(10, y + 14), (50, y - 6), (90, y + 14), (90, y + 28), (50, y + 8), (10, y + 28)]
    pen.poly([(px, py + 3) for px, py in pts], lo)
    pen.poly(pts, mid)
    pen.poly([(10, y + 14), (50, y - 6), (90, y + 14), (90, y + 18), (50, y - 1), (10, y + 18)], hi)


@lru_cache(maxsize=64)
def insignia(rank: int, faction: Optional[str], size: int) -> Image.Image:
    """Rank 1-4 chevrons, 5-9 a barred shield, 10-14 a crowned shield (14 adds a star)."""
    rank = max(0, min(14, int(rank or 0)))
    pen = Pen(max(6, int(size)))
    hi, mid, lo = _metal(rank)
    field_hi, field_lo = ((BLUE, BLUE_LO) if str(faction or "").lower() == "alliance" else (RED, RED_LO))
    if rank == 0:
        pen.ring(50, 50, 30, 6, (70, 76, 92))
        pen.line((30, 70), (70, 30), 6, (70, 76, 92))
    elif rank <= 4:
        n = min(rank, 3)
        top = 50 - (n * 24) / 2.0 + 4
        for i in range(n):
            _chevron(pen, top + i * 24, hi, mid, lo)
        if rank == 4:
            pen.poly(_star_pts(50, top - 14, 13, 5.5), GOLD_HI)
    else:
        shield = [(14, 16), (86, 16), (86, 54), (50, 96), (14, 54)]
        pen.poly(shield, lo)
        pen.poly([(18, 19), (82, 19), (82, 53), (50, 91), (18, 53)], mid)
        pen.poly([(24, 24), (76, 24), (76, 51), (50, 83), (24, 51)], field_lo)
        pen.poly([(24, 24), (50, 24), (50, 83), (24, 51)], field_hi)
        bars = (rank - 4) if rank <= 9 else (rank - 9)
        bars = max(1, min(5, bars))
        for i in range(bars):
            by = 30 + i * 9
            half = 22 - max(0, by - 50) * 0.9
            pen.poly([(50 - half, by), (50 + half, by), (50 + half, by + 5), (50 - half, by + 5)], hi)
        if rank >= 10:
            crown = [(18, 18), (18, 2), (32, 12), (50, 0), (68, 12), (82, 2), (82, 18)]
            pen.poly(crown, GOLD_LO)
            pen.poly([(21, 16), (21, 6), (32, 14), (50, 3), (68, 14), (79, 6), (79, 16)], GOLD)
            for cx in (21, 50, 79):
                pen.circle(cx, 4, 4, RED_HI if rank < 14 else (140, 220, 255))
        if rank == 14:
            pen.poly(_star_pts(50, 58, 16, 7), HOLY_HI)
    return pen.finish()


def paste(img: Image.Image, art: Image.Image, x: int, y: int) -> Tuple[int, int]:
    """Composite ``art`` (RGBA) onto an RGB frame at ``(x, y)``; returns its size."""
    img.paste(art, (int(x), int(y)), art)
    return art.size


def rank_color(rank: int) -> RGB:
    """Bronze for the first PvP ranks (1-4), silver in the middle (5-9), gold at the top (10-14)."""
    if rank <= 4:
        return d.COPPER
    if rank <= 9:
        return d.SILVER
    return d.GOLD


def rank_insignia(img: Image.Image, x: int, y: int, rank: int, faction: Optional[str] = None,
                  scale: int = 1) -> Tuple[int, int]:
    """Paste the rank badge (:func:`insignia`) at ``(x, y)``, about ``9 * scale`` px square.

    Unranked draws a dim dash instead of a badge. Returns the drawn size.
    """
    rank = max(0, min(14, int(rank or 0)))
    scale = max(1, int(scale))
    if rank:
        badge = insignia(rank, faction, 9 * scale + (1 if scale == 1 else 0))
        img.paste(badge, (int(x), int(y)), badge)
        return badge.size
    tile = Image.new("RGBA", (9 * scale, 9 * scale), (0, 0, 0, 0))
    ImageDraw.Draw(tile).rectangle((0, 4 * scale, 9 * scale - 1, 5 * scale - 1), fill=d.DIM + (255,))
    img.paste(tile, (int(x), int(y)), tile)
    return tile.size

