"""The WoW: Forever screens.

Each screen has two designs -- *short* (32 rows) and *tall* (64 rows) -- and
each adapts to three widths: narrow (under 96), normal (96-191) and wide
(192 and up, where the character card gains a stats panel and lists run in
two columns). :func:`render_frame` picks the design, adds a title band and a
status band when the panel has spare rows, and scales the whole frame up in
whole steps on very large panels (256x128 draws the 128x64 design at 2x).

Renderers take ``t``, the seconds since the item came on screen, for the
intro animations (level count-up, XP and rested bars filling, rows sliding
in, the envelope opening) and the continuous ones (embers, foil shimmer,
sunbursts, confetti, sparkles). With animation off they draw the final frame.
"""

import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image

import wowf_art as art
import wowf_draw as d
import wowf_font as font
import wowf_model as model
import wowf_type as T

RGB = Tuple[int, int, int]

DEFAULT_FIELDS = {
    "level": True, "xp": True, "rested": True, "honor": True, "pvp_rank": True, "rank_points": True,
    "gold": True, "mail": True, "guild": True, "item_level": True, "ruleset": True, "reputation": True,
    "professions": True, "durability": True, "zone": False, "legacy": True, "race_class": True,
}


def ease(x: float) -> float:
    """Ease-out cubic on 0-1: fast start, gentle stop (used for every intro animation)."""
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ease_back(x: float) -> float:
    """Overshoots a little before settling -- for things that pop in."""
    x = max(0.0, min(1.0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


class RenderContext:
    """What every renderer needs besides the item: settings, clock and art switches."""

    def __init__(self, now: float = 0.0, animate: bool = True, fields: Optional[Dict[str, bool]] = None,
                 well_rested: int = 0, status: str = "", status_color: RGB = d.GRAY,
                 right: str = ""):
        """What every renderer needs besides the item: the time, animation on/off, the field
        toggles, the Well Rested perk rank and the status band text.
        """
        self.now = now
        self.animate = animate
        self.fields = dict(DEFAULT_FIELDS)
        self.fields.update(fields or {})
        self.well_rested = well_rested
        self.status = status
        self.status_color = status_color
        self.right = right
        #: Set by a frame that keeps moving (marquee, embers, shimmer): the
        #: plugin must keep drawing it rather than cache it.
        self.moving = False

    def on(self, field: str) -> bool:
        """A field (gold, honor...) is turned on in the settings."""
        return bool(self.fields.get(field, True))

    def k(self, t: float, start: float, length: float) -> float:
        """Eased progress of an intro step; 1.0 with animation off."""
        return ease((t - start) / length) if self.animate else 1.0

    def label(self, img: Image.Image, text: object, x: int, y: int, max_w: int, color,
              t: float, align: str = "left", outline: Optional[RGB] = None, scale_: int = 1,
              font_: Optional[str] = None, shadow: Optional[RGB] = None) -> int:
        """Text that always fits ``max_w``: whole, scrolling, or cut at a letter.

        ``font_`` picks a proportional font from :mod:`wowf_type` (``y`` is then
        the top of the capitals); without it the 3x5 font is used.
        """
        if font_:
            return self._tlabel(img, text, x, y, max_w, color, t, align, outline, font_, shadow)
        s = font.normalize(text)
        width = font.text_width(s, scale_)
        if width <= max_w or max_w <= 0:
            return d.text(img, s, x, y, color, scale_, align, outline)
        left = x if align == "left" else (x - max_w // 2 if align == "center" else x - max_w)
        if not self.animate:
            return d.text(img, font.fit(s, max_w, scale_), left, y, color, scale_, "left", outline)
        self.moving = True
        travel = width - max_w
        pause, speed = 1.2, 14.0 * scale_
        cycle = pause * 2 + travel / speed
        phase = t % cycle
        offset = 0 if phase < pause else min(travel, int((phase - pause) * speed))
        strip = Image.new("RGB", (width + 2, font.text_height(scale_) + 2), d.BLACK)
        mask = Image.new("L", strip.size, 0)
        d.text(strip, s, 1, 1, color, scale_, "left", outline)
        font.draw_text(mask, s, 1, 1, 255, scale_, "left", 255 if outline is not None else None)
        box = (offset + 1, 0, offset + 1 + max_w, strip.height)
        img.paste(strip.crop(box), (left, y - 1), mask.crop(box))
        return max_w

    def _tlabel(self, img: Image.Image, text: object, x: int, y: int, max_w: int, color, t: float,
                align: str, outline: Optional[RGB], f: str, shadow: Optional[RGB]) -> int:
        """Draw a label that fits ``max_w``: whole if it fits, else scrolling (animated) or cut."""
        width = T.width(text, f)
        if width <= max_w or max_w <= 0:
            return T.draw(img, text, x, y, color, f, align, outline, shadow)
        left = x if align == "left" else (x - max_w // 2 if align == "center" else x - max_w)
        if not self.animate:
            return T.draw(img, T.fit(text, max_w, f), left, y, color, f, "left", outline, shadow)
        self.moving = True
        travel = width - max_w
        pause, speed = 1.2, 16.0
        cycle = pause * 2 + travel / speed
        phase = t % cycle
        offset = 0 if phase < pause else min(travel, int((phase - pause) * speed))
        top = T.cap(f) + T.descent(f) + 4
        strip = Image.new("RGB", (width + 4, top + 4), d.BLACK)
        T.draw(strip, text, 2, 2, color, f, "left", outline, shadow)
        mask = strip.convert("L").point([0] + [255] * 255)
        box = (offset + 2 - (1 if outline else 0), 0, offset + 2 + max_w, strip.height)
        img.paste(strip.crop(box), (left - (1 if outline else 0), y - 2), mask.crop(box))
        return max_w

    def rested(self, char: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Projected rested XP for ``char`` now, or None when the rested field is off."""
        if not self.on("rested"):
            return None
        return model.rested_now(char, self.now, self.well_rested)

    def gold_text(self, char: Dict[str, Any], short: bool = True) -> Optional[str]:
        """The gold amount as text, or None when the gold field is off or unknown."""
        if not self.on("gold") or char.get("money") is None:
            return None
        return model.fmt_gold(char.get("money"), short)


# ----------------------------------------------------------------------
# frame assembly
# ----------------------------------------------------------------------

ScreenFn = Callable[[RenderContext, Dict[str, Any], int, int, float], Image.Image]


def base_size(width: int, height: int) -> Tuple[int, int, int]:
    """``(scale, base_w, base_h)``: very large panels draw a smaller design at 2x, 3x..."""
    s = max(1, min(int(width) // 128, int(height) // 64))
    return s, max(64, int(width) // s), max(32, int(height) // s)


#: Screens that use every row a panel has (lists) instead of a fixed design.
FLEX_HEIGHT = set()


def render_frame(fn: ScreenFn, ctx: RenderContext, item: Dict[str, Any], width: int, height: int,
                 t: float = 99.0, title: str = "", title_color: RGB = d.GOLD) -> Image.Image:
    """A finished ``width`` x ``height`` frame of one screen item."""
    width, height = max(1, int(width)), max(1, int(height))
    s, bw, bh = base_size(width, height)
    ctx.moving = False
    design_h = bh if fn in FLEX_HEIGHT else (64 if bh >= 64 else 32)
    body = fn(ctx, item, bw, design_h, t)
    base = Image.new("RGB", (bw, bh), d.BLACK)
    extra = bh - design_h
    if extra >= 12:
        head = extra // 2
        base.paste(body, (0, head))
        _title_band(base, 0, 0, bw, head, title, title_color, item)
        _status_band(base, 0, head + design_h, bw, bh - head - design_h, ctx)
    else:
        base.paste(body, (0, extra // 2))
    if s > 1:
        base = base.resize((bw * s, bh * s), Image.NEAREST)
    if base.size == (width, height):
        return base
    out = Image.new("RGB", (width, height), d.BLACK)
    out.paste(base, ((width - base.width) // 2, (height - base.height) // 2))
    return out


def _title_band(img: Image.Image, x: int, y: int, w: int, h: int, title: str, color: RGB,
                item: Dict[str, Any]) -> None:
    """The coloured band across the top of a screen with its title."""
    if h < 6:
        return
    scale_ = 2 if h >= 16 and font.text_width(title, 2) <= w - 16 else 1
    ty = y + (h - 1 - font.text_height(scale_)) // 2
    d.hline(img, x, y + h - 2, w, d.scale(color, 0.45))
    char = item.get("char") or {}
    if char.get("faction"):
        bright, _ = d.faction_colors(char.get("faction"))
        d.rect(img, x + 2, ty, 3 * scale_, font.text_height(scale_), bright)
    else:
        art.paste(img, art.icon("star", 7), x + 1, ty + (font.text_height(scale_) - 7) // 2)
    d.text(img, font.fit(title, w - 12, scale_), x + 9, ty, color, scale_)


def _status_band(img: Image.Image, x: int, y: int, w: int, h: int, ctx: RenderContext) -> None:
    """The thin band along the bottom with "SYNCED 5M AGO" (orange when stale)."""
    if h < 6:
        return
    ty = y + (h - font.text_height()) // 2 + 1
    d.hline(img, x, y + 1, w, d.DIM)
    right_w = font.text_width(ctx.right) + 4 if ctx.right else 0
    if ctx.status:
        d.text(img, font.fit(ctx.status, w - 4 - right_w), x + 2, ty, ctx.status_color)
    if ctx.right:
        d.text(img, ctx.right, x + w - 2, ty, d.GRAY, 1, "right")


def side_by_side(ctx: RenderContext, left: ScreenFn, left_item: Dict[str, Any],
                 right: ScreenFn, right_item: Dict[str, Any], w: int, h: int, t: float,
                 left_w: int = 128) -> Image.Image:
    """Two screens next to each other on a wide panel (192+ px): ``left`` gets ``left_w`` px."""
    img = Image.new("RGB", (w, h), d.BLACK)
    left_w = min(left_w, w - 64)
    img.paste(left(ctx, left_item, left_w, h, t), (0, 0))
    d.rect(img, left_w, 0, 1, h, d.DIM)
    img.paste(right(ctx, right_item, w - left_w - 1, h, t), (left_w + 1, 0))
    return img


def pair(ctx: RenderContext, fn: ScreenFn, item: Dict[str, Any], w: int, h: int, t: float,
         min_half: int = 96) -> Optional[Image.Image]:
    """Two items side by side on a wide panel (``item["pair"]``), or None."""
    second = item.get("pair")
    if w < 2 * min_half or not second:
        return None
    half = (w - 1) // 2
    img = Image.new("RGB", (w, h), d.BLACK)
    img.paste(fn(ctx, dict(item, pair=None), half, h, t), (0, 0))
    d.rect(img, half, 0, 1, h, d.DIM)
    img.paste(fn(ctx, dict(second, pair=None), w - half - 1, h, t), (half + 1, 0))
    return img


# ----------------------------------------------------------------------
# shared pieces
# ----------------------------------------------------------------------

def _emblem_panel(ctx: RenderContext, img: Image.Image, char: Dict[str, Any], x: int, y: int,
                  w: int, h: int, size: int, t: float, top: Optional[int] = None) -> None:
    """Faction wash, rising embers in the class colour, and the class medallion."""
    bright, dark = d.faction_colors(char.get("faction"))
    cc = d.class_color(char.get("class"))
    d.vgrad(img, x, y, w, h, d.scale(dark, 1.15), d.BLACK)
    if ctx.animate:
        d.embers(img, x, y, w, h, t, cc, count=max(4, w * h // 90))
        ctx.moving = True
    size = max(8, min(size, w - 2, h - 2))
    pop = ease_back((t - 0.05) / 0.5) if ctx.animate else 1.0
    gx = x + (w - size) // 2
    gy = y + ((h - size) // 2 if top is None else top)
    med = art.medallion(char.get("class"), size, model.is_max_level(char))
    if pop < 0.999:
        zs = max(2, int(round(size * max(0.2, min(1.15, pop)))))
        med = med.resize((zs, zs), Image.BILINEAR)
        art.paste(img, med, gx + (size - zs) // 2, gy + (size - zs) // 2)
    else:
        art.paste(img, med, gx, gy)
    d.rect(img, x + w - 1, y, 1, h, d.scale(bright, 0.45))


def _level_text(char: Dict[str, Any], k: float) -> str:
    """The level as shown while it counts up on entry (``k`` = animation progress 0-1)."""
    level = int(char.get("level") or 0)
    if not level:
        return "?"
    return str(max(1, int(round(level * k))))


def _level(img: Image.Image, char: Dict[str, Any], x: int, y: int, k: float, f: str = "num",
           align: str = "left") -> int:
    """The level in polished gold numerals; returns the width."""
    color = d.GOLD_HI if model.is_max_level(char) else d.GOLD
    return T.draw(img, _level_text(char, k), x, y, T.metal(color), f, align, shadow=d.scale(d.GOLD, 0.25))


def _xp_section(ctx: RenderContext, img: Image.Image, char: Dict[str, Any], x: int, y: int, w: int, h: int,
                t: float, start: float = 0.6, ticks: int = 0) -> None:
    """The XP bar (purple XP + blue rested), or a gold MAX bar at the level cap."""
    if model.is_max_level(char):
        d.meter(img, x, y, w, h, 1.0, d.scale(d.GOLD, 0.8), d.GOLD_HI, ctx.k(t, start, 0.8))
        if ctx.animate:
            pos = ((t * 40) % (w + 60)) - 20
            d.shimmer(img, x, y, w, h, x + pos, 3, 0.5)
            ctx.moving = True
        return
    frac = model.xp_fraction(char)
    if frac is None or not ctx.on("xp"):
        return
    r = ctx.rested(char)
    rested = (r or {}).get("frac", 0.0)
    d.xp_bar(img, x, y, w, h, frac, rested, ctx.k(t, start, 0.9), ctx.k(t, start + 0.9, 0.6), ticks)


def _seen_text(ctx: RenderContext, char: Dict[str, Any]) -> str:
    """"Played 2d ago"-style text, or "" if we don't know."""
    seen = model.last_seen(char)
    if not seen:
        return ""
    age = ctx.now - seen
    if age < 0:
        return ""
    return "SEEN JUST NOW" if age < 120 else f"SEEN {model.fmt_duration(age)} AGO"


def _chips(ctx: RenderContext, img: Image.Image, char: Dict[str, Any], x: int, y: int, max_w: int,
           t: float, include: Sequence[str] = ("mail", "gold", "ilvl", "rank", "rested", "hk", "seen")) -> int:
    """A row of icon+value chips (3x5 values, ``y`` = text top), dropped from the right when out of room."""
    cursor = x
    right = x + max_w
    mail = model.mail_info(char, ctx.now) if ctx.on("mail") else None
    pieces: List[Tuple[str, Any]] = []
    for name in include:
        if name == "mail" and mail:
            pieces.append(("mail", mail))
        elif name == "gold":
            g = ctx.gold_text(char)
            if g:
                pieces.append(("gold", g))
        elif name == "ilvl" and ctx.on("item_level") and char.get("ilvl"):
            pieces.append(("ilvl", f"IL{char['ilvl']}"))
        elif name == "rank" and ctx.on("pvp_rank") and char.get("rank"):
            pieces.append(("rank", int(char["rank"])))
        elif name == "rested":
            r = ctx.rested(char)
            if r and r["frac"] > 0.005:
                pieces.append(("rested", f"{int(round(r['frac'] * 100))}%"))
        elif name == "hk" and ctx.on("honor") and char.get("honorable_kills") and char.get("honor") is None:
            pieces.append(("hk", f"{model.fmt_thousands(char['honorable_kills'])} HK"))
        elif name == "seen" and not pieces:
            seen = _seen_text(ctx, char)
            if seen:
                pieces.append(("seen", seen))
    for kind, value in pieces:
        if kind == "mail":
            label = str(value["count"]) if value["count"] else ""
            need = 9 + (font.text_width(label) + 1 if label else 0)
            if cursor + need > right:
                break
            blink = (not ctx.animate) or int(t * 2) % 2 == 0
            if ctx.animate:
                ctx.moving = True
            env = art.icon("envelope", 9)
            if not blink:
                env = Image.eval(env, lambda v: v // 2)
            art.paste(img, env, cursor, y - 2)
            if label:
                d.text(img, label, cursor + 10, y, d.WHITE)
            cursor += need + 3
        elif kind == "gold":
            need = 8 + font.text_width(value)
            if cursor + need > right:
                break
            art.paste(img, art.icon("coin", 7), cursor, y - 1)
            d.text(img, value, cursor + 8, y, d.GOLD)
            cursor += need + 3
        elif kind == "ilvl":
            need = font.text_width(value)
            if cursor + need > right:
                break
            d.text(img, value, cursor, y, d.mix(d.QUALITY_COLORS["rare"], d.WHITE, 0.3))
            cursor += need + 3
        elif kind == "rank":
            label = f"R{value}"
            need = 10 + font.text_width(label)
            if cursor + need > right:
                break
            art.rank_insignia(img, cursor, y - 2, value, char.get("faction"))
            d.text(img, label, cursor + 10, y, art.rank_color(value))
            cursor += need + 3
        elif kind == "rested":
            need = 5 + font.text_width(value)
            if cursor + need > right:
                break
            d.rect(img, cursor, y + 1, 3, 3, d.RESTED_BLUE)
            d.text(img, value, cursor + 5, y, d.ICE)
            cursor += need + 3
        elif kind == "hk":
            need = 9 + font.text_width(value)
            if cursor + need > right:
                break
            art.paste(img, art.icon("swords", 7), cursor, y - 1)
            d.text(img, value, cursor + 9, y, d.mix(d.RED, d.WHITE, 0.45))
            cursor += need + 3
        elif kind == "seen":
            fitted = font.fit(value, right - cursor)
            d.text(img, fitted, cursor, y, d.GRAY)
            cursor += font.text_width(fitted) + 3
    return cursor - x


def _ruleset_tag(img: Image.Image, char: Dict[str, Any], x: int, y: int, align: str = "left") -> int:
    """The PVP / RP / HC tag; returns its width (0 on normal realms, which get no tag)."""
    rs = model.RULESETS.get(str(char.get("ruleset") or ""), "")
    if not rs or rs == "NORMAL":
        return 0
    color = {"PVP": (200, 30, 40), "RP": (60, 160, 90), "HC": (110, 110, 120)}.get(rs, d.DIM)
    w = font.text_width(rs) + 4 + (8 if rs == "HC" else 0)
    left = x - w if align == "right" else x
    d.rect(img, left, y, w, 7, color)
    d.hline(img, left, y, w, d.mix(color, d.WHITE, 0.35))
    d.hline(img, left, y + 6, w, d.scale(color, 0.6))
    if rs == "HC":
        art.paste(img, art.icon("skull", 7), left + 1, y)
        d.text(img, rs, left + 10, y + 1, d.WHITE)
    else:
        d.text(img, rs, left + 2, y + 1, d.WHITE)
    return w


def _race_class(char: Dict[str, Any], upper: bool = True) -> str:
    """"ORC WARRIOR" (or mixed case)."""
    race = model.RACE_NAMES.get(str(char.get("race") or ""), str(char.get("race") or "").title())
    cls = str(char.get("class") or "").replace("deathknight", "death knight").replace("demonhunter", "demon hunter")
    text = " ".join(p for p in (race, cls.title()) if p)
    return text.upper() if upper else text


def _guild(char: Dict[str, Any]) -> str:
    """The guild in angle brackets, or ""."""
    g = char.get("guild")
    return f"<{g}>" if g else ""


def _name_color(char: Dict[str, Any]):
    """The name's colour: a gradient of the class colour."""
    cc = d.class_color(char.get("class"))
    return T.gradient(d.mix(cc, d.WHITE, 0.45), cc)


def _faction_head(img: Image.Image, char: Dict[str, Any], x: int, y: int, w: int, h: int) -> None:
    """A faction-coloured header band with a bright rule under it."""
    bright, dark = d.faction_colors(char.get("faction"))
    d.hgrad(img, x, y, w, h, d.scale(bright, 0.40), d.scale(dark, 0.35))
    d.hline(img, x, y + h, w, d.scale(bright, 0.8))


# ----------------------------------------------------------------------
# S1 character card
# ----------------------------------------------------------------------

def character(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: ``{"char": {...}}``, or ``{"pairing": {...}}`` for the pair-your-PC card."""
    if item.get("pairing"):
        return pairing(ctx, item["pairing"], w, h, t)
    if w >= 192:
        return side_by_side(ctx, character, item, stats_panel, item, w, h, t, 128)
    char = item["char"]
    if h >= 64:
        return _card_tall(ctx, char, w, t) if w >= 96 else _card_tall_narrow(ctx, char, w, t)
    return _card_short(ctx, char, w, t) if w >= 96 else _card_short_narrow(ctx, char, w, t)


def _card_short(ctx: RenderContext, char: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The character card on a 32-row panel, 128+ px wide."""
    img = Image.new("RGB", (w, 32), d.BLACK)
    cc = d.class_color(char.get("class"))
    _emblem_panel(ctx, img, char, 0, 0, 28, 32, 26, t)
    x0 = 31
    avail = w - x0 - 2
    tag_w = _ruleset_tag(img, char, w - 1, 1, "right") if ctx.on("ruleset") else 0
    ctx.label(img, model.full_name(char), x0, 1, avail - (tag_w + 3 if tag_w else 0), _name_color(char), t,
              font_="small")
    k = ctx.k(t, 0.15, 0.9)
    lw = _level(img, char, x0, 10, k)
    tx = x0 + lw + 4
    room = w - tx - 2
    if ctx.on("race_class"):
        ctx.label(img, _race_class(char, False), tx, 10, room, d.mix(cc, d.WHITE, 0.6), t, font_="small")
    guild = ctx.on("guild") and char.get("guild")
    if guild:
        ctx.label(img, _guild(char), tx, 17, room, d.mix(d.GREEN, d.WHITE, 0.15), t)
    _chips(ctx, img, char, x0, 24 if guild else 22, avail, t)
    _xp_section(ctx, img, char, x0, 30 if guild else 29, avail, 2 if guild else 3, t)
    return img


def _card_short_narrow(ctx: RenderContext, char: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The character card on a 32-row panel under 128 px (64x32)."""
    img = Image.new("RGB", (w, 32), d.BLACK)
    cc = d.class_color(char.get("class"))
    _faction_head(img, char, 0, 0, w, 9)
    ctx.label(img, model.display_name(char), w // 2, 1, w - 2, _name_color(char), t, "center", font_="small")
    art.paste(img, art.medallion(char.get("class"), 17, model.is_max_level(char)), 1, 11)
    k = ctx.k(t, 0.15, 0.9)
    lw = _level(img, char, 21, 12, k)
    rx = 21 + lw + 3
    mail = model.mail_info(char, ctx.now) if ctx.on("mail") else None
    if mail and rx + 9 <= w - 1:
        blink = (not ctx.animate) or int(t * 2) % 2 == 0
        if ctx.animate:
            ctx.moving = True
        env = art.icon("envelope", 9)
        art.paste(img, env if blink else Image.eval(env, lambda v: v // 2), w - 10, 12)
    elif rx + 14 <= w and ctx.on("ruleset"):
        _ruleset_tag(img, char, w - 1, 12, "right")
    r = ctx.rested(char)
    line, color = "", d.GOLD
    if r and r["frac"] > 0.005:
        line, color = f"RESTED {int(round(r['frac'] * 100))}%", d.ICE
    elif ctx.gold_text(char):
        line = ctx.gold_text(char) or ""
    elif ctx.on("race_class"):
        line, color = str(char.get("class") or "").upper(), d.mix(cc, d.WHITE, 0.4)
    if line:
        d.text(img, font.fit(line, w - 22), 21, 23, color)
    _xp_section(ctx, img, char, 1, 29, w - 2, 3, t)
    return img


def _card_tall(ctx: RenderContext, char: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The character card on a 64-row panel, 128+ px wide."""
    img = Image.new("RGB", (w, 64), d.BLACK)
    cc = d.class_color(char.get("class"))
    bright, dark = d.faction_colors(char.get("faction"))
    # header: faction band, crest, bold name, ruleset tag
    _faction_head(img, char, 0, 0, w, 14)
    art.paste(img, art.crest(char.get("faction"), 13), 2, 1)
    tag_w = _ruleset_tag(img, char, w - 2, 4, "right") if ctx.on("ruleset") else 0
    nx = 18
    name = model.full_name(char)
    room = w - nx - 3 - (tag_w + 3 if tag_w else 0)
    f = "bold" if T.width(name, "bold") <= room else "small"
    ctx.label(img, name, nx, 3 if f == "bold" else 4, room, _name_color(char), t, font_=f, shadow=d.BLACK)
    # emblem column
    _emblem_panel(ctx, img, char, 0, 15, 38, 49, 34, t, top=2)
    if ctx.on("race_class"):
        cls = str(char.get("class") or "").title()
        ctx.label(img, cls, 19, 54, 36, T.gradient(d.mix(cc, d.WHITE, 0.4), cc), t, "center", font_="small")
    # level + identity
    x0 = 42
    avail = w - x0 - 2
    k = ctx.k(t, 0.2, 1.0)
    lw = _level(img, char, x0, 18, k, "big")
    tx = x0 + lw + 5
    room = w - tx - 2
    if ctx.on("race_class"):
        race = model.RACE_NAMES.get(str(char.get("race") or ""), str(char.get("race") or "").title())
        ctx.label(img, race or "?", tx, 18, room, d.WHITE, t, font_="small")
    if ctx.on("guild") and char.get("guild"):
        ctx.label(img, _guild(char), tx, 26, room, d.mix(d.GREEN, d.WHITE, 0.2), t, font_="small")
    elif char.get("title"):
        ctx.label(img, str(char["title"]), tx, 26, room, d.GRAY, t, font_="small")
    # XP block
    y = 34
    frac = model.xp_fraction(char)
    r = ctx.rested(char)
    if model.is_max_level(char):
        d.text(img, "MAX LEVEL", x0, y, d.GOLD_HI)
        _xp_section(ctx, img, char, x0, y + 7, avail, 4, t)
    elif frac is not None and ctx.on("xp"):
        d.text(img, "XP", x0, y, d.mix(d.XP_PURPLE, d.WHITE, 0.4))
        pct = f"{int(frac * 100)}%"
        d.text(img, pct, x0 + 10, y, d.WHITE)
        right = ""
        if r and r["frac"] > 0.005:
            right = f"+{int(round(r['frac'] * 100))}% RESTED"
        elif char.get("xp") is not None and char.get("xp_max"):
            right = f"{model.fmt_thousands(char['xp'])}/{model.fmt_thousands(char['xp_max'])}"
        if right and font.text_width(right) <= avail - 30:
            d.text(img, right, w - 2, y, d.ICE if right.startswith("+") else d.GRAY, 1, "right")
        _xp_section(ctx, img, char, x0, y + 7, avail, 4, t, ticks=10)
    else:
        y -= 11
    # chips: gold, mail, item level, rank, rested (or honorable kills when that's all PvP has)
    used = _chips(ctx, img, char, x0, y + 14, avail, t, ("mail", "gold", "ilvl", "rank", "hk"))
    yy = y + 14 + (8 if used else 0)
    # honor, or the top reputation when there is nothing else to show
    if ctx.on("honor") and char.get("honor") is not None and yy + 6 <= 63:
        art.paste(img, art.icon("swords", 7), x0, yy - 1)
        hv = model.fmt_thousands(char["honor"])
        d.text(img, hv, x0 + 9, yy, d.WHITE)
        d.text(img, "HONOR", x0 + 11 + font.text_width(hv), yy, d.GRAY)
        yy += 8
    reps = char.get("reps") or []
    if ctx.on("reputation") and reps and yy + 7 <= 63:
        top = sorted(reps, key=lambda rp: (-int(rp.get("standing") or 0), -model.rep_fraction(rp)))[0]
        tier = int(top.get("standing") or 0)
        col = d.standing_color(tier)
        label = model.STANDING_SHORT[tier]
        d.text(img, label, w - 2, yy, col, 1, "right")
        ctx.label(img, str(top.get("name") or "").upper(), x0, yy, avail - font.text_width(label) - 4, d.WHITE, t)
        d.meter(img, x0, yy + 6, avail, 1, model.rep_fraction(top), d.scale(col, 0.7), col, ctx.k(t, 0.8, 0.8))
        yy += 8
    seen = _seen_text(ctx, char)
    if seen and yy + 5 <= 63 and not (ctx.on("zone") and char.get("zone")):
        d.text(img, font.fit(seen, avail), x0, yy, d.GRAY)
    elif ctx.on("zone") and char.get("zone") and yy + 5 <= 63:
        ctx.label(img, str(char["zone"]).upper(), x0, yy, avail, d.GRAY, t)
    return img


def _durability(img: Image.Image, char: Dict[str, Any], x: int, y: int) -> int:
    """Anvil icon plus the lowest durability %; returns the width drawn."""
    pct = int(char.get("durability") or 0)
    color = d.RED if pct < 25 else (d.YELLOW if pct < 60 else d.GREEN)
    art.paste(img, art.icon("anvil", 8), x, y)
    return 10 + d.text(img, f"{pct}%", x + 10, y + 1, color)


def _card_tall_narrow(ctx: RenderContext, char: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The character card on a 64-row panel under 128 px."""
    img = Image.new("RGB", (w, 64), d.BLACK)
    cc = d.class_color(char.get("class"))
    _faction_head(img, char, 0, 0, w, 10)
    ctx.label(img, model.display_name(char), w // 2, 2, w - 4, _name_color(char), t, "center", font_="small",
              shadow=d.BLACK)
    _emblem_panel(ctx, img, char, 0, 11, 28, 28, 26, t)
    k = ctx.k(t, 0.2, 1.0)
    d.text(img, "LVL", 31, 13, d.scale(d.GOLD, 0.7))
    _level(img, char, 31, 20, k)
    if ctx.on("ruleset"):
        _ruleset_tag(img, char, w - 1, 12, "right")
    y = 41
    if ctx.on("race_class"):
        ctx.label(img, _race_class(char, False), w // 2, y, w - 2, d.mix(cc, d.WHITE, 0.45), t, "center",
                  font_="small")
        y += 9
    if not _chips(ctx, img, char, 2, y, w - 4, t, ("mail", "gold", "hk")):
        r = ctx.rested(char)
        if r and r["frac"] > 0.005:
            d.text(img, f"RESTED {int(round(r['frac'] * 100))}%", w // 2, y, d.ICE, 1, "center")
        elif ctx.on("pvp_rank") and char.get("rank"):
            art.rank_insignia(img, 2, y - 2, int(char["rank"]), char.get("faction"))
            d.text(img, font.fit(model.rank_name(char["rank"], char.get("faction"), True), w - 16), 13, y,
                   art.rank_color(int(char["rank"])))
    _xp_section(ctx, img, char, 2, 59, w - 4, 4, t)
    return img


def stats_panel(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """The wide card's companion: every enabled stat as icon + value rows."""
    img = Image.new("RGB", (w, h), d.BLACK)
    char = item["char"]
    rows = _stat_rows(ctx, char)
    if not rows:
        d.text(img, "NO EXTRA DATA", w // 2, h // 2 - 2, d.GRAY, 1, "center")
        return img
    row_h = 8 if h < 64 else 9
    top = 1 if h < 64 else 2
    per_col = max(1, (h - top) // row_h)
    columns = 2 if w >= 120 else 1
    col_w = (w - 2 - (columns - 1) * 4) // columns
    for i, (icon, label, value, color) in enumerate(rows[:per_col * columns]):
        col, line = divmod(i, per_col)
        x = 2 + col * (col_w + 4)
        y = top + line * row_h
        k = ctx.k(t, 0.3 + i * 0.08, 0.4)
        if k <= 0.02:
            continue
        dx = int(round((1 - k) * 12))
        icon(img, x + dx, y)
        lx = x + dx + 8
        vw = font.text_width(value)
        d.text(img, value, x + col_w, y + 1, color, 1, "right")
        d.text(img, font.fit(label, col_w - 8 - vw - 3), lx, y + 1, d.GRAY)
    return img


def _stat_rows(ctx: RenderContext, char: Dict[str, Any]) -> List[Tuple[Any, str, str, RGB]]:
    """The stat lines for the card's side panel: ``(icon, label, value, colour)``,
    only for fields that are turned on and known.
    """
    rows: List[Tuple[Any, str, str, RGB]] = []

    def ic(name: str, size: int = 7, dy: int = 0):
        return lambda im, x, y: art.paste(im, art.icon(name, size), x, y + dy)

    r = ctx.rested(char)
    if r:
        rows.append((ic("moon"), "RESTED", f"{int(round(r['frac'] * 100))}%", d.ICE))
    if ctx.on("honor") and char.get("honor") is not None:
        rows.append((ic("swords"), "HONOR", model.fmt_thousands(char["honor"]), d.WHITE))
    if ctx.on("pvp_rank") and char.get("rank"):
        rk = int(char["rank"])
        rows.append((lambda im, x, y: art.rank_insignia(im, x - 1, y - 1, rk, char.get("faction")), "RANK",
                     model.rank_name(rk, char.get("faction"), True), art.rank_color(rk)))
    if ctx.on("honor") and char.get("honorable_kills") and char.get("honor") is None:
        rows.append((ic("swords"), "KILLS", model.fmt_thousands(char["honorable_kills"]), d.mix(d.RED, d.WHITE, 0.45)))
    rec = model.bg_record(char)
    if ctx.on("honor") and rec:
        rows.append((ic("flag"), "BG W-L", f"{rec[0]}-{rec[1]}", d.WHITE))
    g = ctx.gold_text(char)
    if g:
        rows.append((ic("coin"), "GOLD", g, d.GOLD))
    mail = model.mail_info(char, ctx.now) if ctx.on("mail") else None
    if mail:
        rows.append((ic("envelope"), "MAIL", str(mail["count"] or "NEW"), d.GOLD_HI))
    if ctx.on("item_level") and char.get("ilvl"):
        rows.append((ic("gem"), "ITEM LVL", str(char["ilvl"]), d.mix(d.QUALITY_COLORS["epic"], d.WHITE, 0.35)))
    if ctx.on("durability") and char.get("durability") is not None:
        pct = int(char["durability"])
        color = d.RED if pct < 25 else (d.YELLOW if pct < 60 else d.GREEN)
        rows.append((ic("anvil"), "REPAIR", f"{pct}%", color))
    if ctx.on("legacy") and char.get("legacy_spent") is not None:
        rows.append((ic("star"), "LEGACY", f"{char['legacy_spent']}/{model.LEGACY_SPEND_CAP}", d.LEGACY))
    if char.get("bags_free") is not None:
        free = int(char["bags_free"])
        rows.append((ic("bag"), "BAGS", f"{free} FREE", d.RED if free <= 2 else d.WHITE))
    if ctx.on("zone") and char.get("zone"):
        rows.append((ic("flag"), "", str(char["zone"]), d.WHITE))
    if ctx.on("professions"):
        for p in (char.get("professions") or [])[:2]:
            rows.append((ic("book"), str(p["name"]).upper(), str(p["skill"]), d.WHITE))
    if ctx.on("reputation") and char.get("reps"):
        top = sorted(char["reps"], key=lambda rp: (-int(rp.get("standing") or 0), -model.rep_fraction(rp)))[0]
        tier = int(top.get("standing") or 0)
        rows.append((lambda im, x, y, c=d.standing_color(tier): d.rect(im, x + 1, y + 1, 5, 5, c),
                     str(top.get("name") or "").upper(), model.STANDING_SHORT[tier], d.standing_color(tier)))
    seen = model.last_seen(char)
    if seen and ctx.now - seen >= 0:
        age = ctx.now - seen
        rows.append((ic("moon"), "SEEN", "NOW" if age < 120 else model.fmt_duration(age), d.GRAY))
    return rows


# ----------------------------------------------------------------------
# S2 rested XP
# ----------------------------------------------------------------------

def rested(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: ``{"char", "pair"?}``."""
    both = pair(ctx, rested, item, w, h, t)
    if both is not None:
        return both
    char = item["char"]
    r = model.rested_now(char, ctx.now, ctx.well_rested) or {"frac": 0.0, "cap_frac": 1.5, "full_in": None,
                                                            "full": False, "growing": False, "xp_frac": 0.0,
                                                            "bubbles": 0}
    if h >= 64:
        return _rested_tall(ctx, char, r, w, t)
    return _rested_short(ctx, char, r, w, t)


def _zzz(ctx: RenderContext, img: Image.Image, x: int, y: int, t: float, color: RGB = d.ICE) -> None:
    """Three Zs drifting up and fading, on a loop."""
    for i in range(3):
        phase = ((t * 0.6 + i / 3.0) % 1.0) if ctx.animate else (0.2 + i * 0.3)
        zx = x + i * 4 + int(round(math.sin(phase * 6.28) * 1))
        zy = y + int(round((1 - phase) * 8))
        d.text(img, "Z", zx, zy, d.scale(color, 0.4 + 0.6 * (1 - phase)))
    if ctx.animate:
        ctx.moving = True


def _rested_status(char: Dict[str, Any], r: Dict[str, Any]) -> Tuple[str, RGB]:
    """The rested line's text and colour: fully rested, time until full, or not resting."""
    if r.get("full"):
        return "FULLY RESTED", d.GOLD
    if r.get("full_in") and r.get("growing"):
        return f"FULL IN {model.fmt_duration(r['full_in'])}", d.WHITE
    if not r.get("growing"):
        return "PLAYING NOW", d.GREEN
    return "", d.WHITE


def _rested_short(ctx: RenderContext, char: Dict[str, Any], r: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The rested-XP screen on a 32-row panel."""
    img = Image.new("RGB", (w, 32), d.BLACK)
    narrow = w < 96
    pct = f"{int(round(r['frac'] * 100 * ctx.k(t, 0.2, 1.0)))}%"
    if narrow:
        ctx.label(img, model.display_name(char), 1, 1, w - 16, _name_color(char), t, font_="small")
        d.text(img, f"{char.get('level') or '?'}", w - 2, 2, d.GOLD, 1, "right")
        pw = T.draw(img, pct, 1, 10, T.metal(d.ICE), "num", shadow=d.scale(d.RESTED_BLUE, 0.4))
        if char.get("resting") and pw + 14 <= w:
            _zzz(ctx, img, w - 13, 7, t)
        status, color = _rested_status(char, r)
        if status:
            short = status.replace("FULLY RESTED", "FULL!").replace("FULL IN ", "FULL ").replace("PLAYING NOW", "ONLINE")
            d.text(img, font.fit(short, w - 2), 1, 22, color)
        _xp_section(ctx, img, char, 1, 29, w - 2, 3, t, 0.3)
        return img
    # icon block
    d.vgrad(img, 0, 0, 26, 32, (10, 26, 60), d.BLACK)
    art.paste(img, art.medallion(char.get("class"), 18), 4, 2)
    if char.get("resting"):
        _zzz(ctx, img, 6, 19, t)
    else:
        d.text(img, "OUT", 13, 24, d.GRAY, 1, "center")
    d.rect(img, 25, 0, 1, 32, d.scale(d.RESTED_BLUE, 0.4))
    x0 = 29
    avail = w - x0 - 2
    head = f"{model.display_name(char)}"
    lvl = f"LV {char.get('level') or '?'}"
    ctx.label(img, head, x0, 1, avail - font.text_width(lvl) - 4, _name_color(char), t, font_="small")
    d.text(img, lvl, w - 2, 2, d.GOLD, 1, "right")
    pw = T.draw(img, pct, x0, 10, T.metal(d.ICE), "num", shadow=d.scale(d.RESTED_BLUE, 0.4))
    d.text(img, "RESTED", x0 + pw + 3, 10, d.RESTED_BLUE)
    d.text(img, f"{r.get('bubbles', 0)} BUBBLES", x0 + pw + 3, 16, d.GRAY)
    status, color = _rested_status(char, r)
    if status:
        if r.get("full") and ctx.animate:
            color = d.mix(d.GOLD, d.GOLD_HI, 0.5 + 0.5 * math.sin(t * 4))
            ctx.moving = True
        d.text(img, font.fit(status, avail), x0, 22, color)
    _xp_section(ctx, img, char, x0, 29, avail, 3, t, 0.3)
    return img


def _rested_tall(ctx: RenderContext, char: Dict[str, Any], r: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The rested-XP screen on a 64-row panel."""
    img = Image.new("RGB", (w, 64), d.BLACK)
    d.vgrad(img, 0, 0, w, 64, (6, 16, 40), d.BLACK)
    if ctx.animate:
        d.sparkles(img, 0, 0, w, 30, t, d.ICE, 5)
        ctx.moving = True
    ctx.label(img, model.full_name(char), 2, 2, w - 30, _name_color(char), t, font_="small", shadow=d.BLACK)
    d.text(img, f"LV {char.get('level') or '?'}", w - 2, 3, d.GOLD, 1, "right")
    k = ctx.k(t, 0.2, 1.1)
    pct = f"{int(round(r['frac'] * 100 * k))}%"
    pw = T.draw(img, pct, 2, 13, T.metal(d.ICE), "big" if w >= 96 else "num", shadow=d.scale(d.RESTED_BLUE, 0.4))
    lx = 2 + pw + 4
    if w - lx >= 30:
        d.text(img, "RESTED", lx, 12, d.RESTED_BLUE)
        d.text(img, f"{r.get('bubbles', 0)} BUBBLES", lx, 19, d.GRAY)
    if char.get("resting") and w - lx >= 44:
        art.paste(img, art.icon("moon", 12), w - 14, 12)
        _zzz(ctx, img, w - 28, 10, t)
    # pool meter: how full the rested pool is, out of its cap
    cap = r.get("cap_frac") or 1.5
    d.text(img, "POOL", 2, 30, d.GRAY)
    d.meter(img, 22, 30, w - 24 - 20, 5, r["frac"] / cap, d.scale(d.RESTED_BLUE, 0.8), d.ICE, ctx.k(t, 0.4, 1.0))
    d.text(img, f"{int(round(r['frac'] / cap * 100))}%", w - 2, 30, d.ICE, 1, "right")
    status, color = _rested_status(char, r)
    if status:
        if r.get("full") and ctx.animate:
            color = d.mix(d.GOLD, d.GOLD_HI, 0.5 + 0.5 * math.sin(t * 4))
        d.text(img, font.fit(status, w - 4), 2, 39, color)
    logout = model._num(char.get("logout_at"))
    if logout and r.get("growing"):
        place = "INN" if char.get("resting") else "OUTDOORS"
        d.text(img, font.fit(f"OFFLINE {model.fmt_duration(ctx.now - logout)}  {place}", w - 4), 2, 46, d.GRAY)
    _xp_section(ctx, img, char, 2, 56, w - 4, 5, t, 0.3, ticks=20 if w >= 100 else 10)
    return img


# ----------------------------------------------------------------------
# S3 PvP season
# ----------------------------------------------------------------------

def pvp(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: ``{"char", "season"?, "rp_cap"?, "pair"?}``."""
    both = pair(ctx, pvp, item, w, h, t)
    if both is not None:
        return both
    char = item["char"]
    if (char.get("honor") is None or not ctx.on("honor")) and not (ctx.on("pvp_rank") and char.get("rank")):
        return _pvp_record(ctx, item, char, w, h, t)
    if h >= 64:
        return _pvp_tall(ctx, item, char, w, t)
    return _pvp_short(ctx, item, char, w, t)


def _pvp_record(ctx: RenderContext, item: Dict[str, Any], char: Dict[str, Any], w: int, h: int,
                t: float) -> Image.Image:
    """PvP from the Battle.net summary alone: lifetime kills and the battleground record."""
    img = Image.new("RGB", (w, h), d.BLACK)
    tall = h >= 64
    narrow = w < 96
    bright, dark = d.faction_colors(char.get("faction"))
    kills = int(char.get("honorable_kills") or 0)
    rec = model.bg_record(char)
    k = ctx.k(t, 0.25, 1.0)
    y0 = 0
    if tall:
        _faction_head(img, char, 0, 0, w, 10)
        T.draw(img, "Field of Honor" if not narrow else "PvP", 2, 2, d.WHITE, "small", shadow=d.BLACK)
        ctx.label(img, model.display_name(char), w - 2, 3, w // 2 - 4, d.class_color(char.get("class")), t, "right")
        y0 = 11
    # left: crossed swords in the faction wash
    pw = (40 if tall else 30) if not narrow else (22 if tall else 0)
    if pw:
        d.vgrad(img, 0, y0, pw, h - y0, d.scale(dark, 1.2), d.BLACK)
        d.ellipse(img, pw / 2, y0 + (h - y0) / 2, pw * 0.45, pw * 0.45, d.scale(bright, 0.18))
        size = pw - 4
        pop = ease_back((t - 0.05) / 0.5) if ctx.animate else 1.0
        sw = art.icon("swords", size)
        if pop < 0.999:
            zs = max(2, int(round(size * max(0.2, min(1.15, pop)))))
            sw = sw.resize((zs, zs), Image.BILINEAR)
        art.paste(img, sw, (pw - sw.width) // 2, y0 + (h - y0 - sw.height) // 2)
        d.rect(img, pw - 1, y0, 1, h - y0, d.scale(bright, 0.45))
    x0 = pw + 3 if pw else 2
    avail = w - x0 - 2
    y = y0 + (3 if tall else 1)
    if not tall:
        head = model.display_name(char) if narrow else model.full_name(char)
        ctx.label(img, head, x0, y, avail, _name_color(char), t, font_="small")
        y += 9
    # kills
    shown = model.fmt_thousands(int(round(kills * k)))
    f = "big" if tall and not narrow else "num"
    kw = T.draw(img, shown, x0, y, T.metal(d.mix(d.RED, d.WHITE, 0.3)), f, shadow=d.scale(d.RED, 0.25))
    lab_x = x0 + kw + 4
    capn = T.cap(f)
    if w - lab_x - 2 >= font.text_width("HONORABLE KILLS"):
        d.text(img, "HONORABLE KILLS", lab_x, y + capn - 5, d.GRAY)
    elif capn >= 10 and w - lab_x - 2 >= font.text_width("HONORABLE"):
        d.text(img, "HONORABLE", lab_x, y, d.GRAY)
        d.text(img, "KILLS", lab_x, y + 6, d.GRAY)
    elif w - lab_x - 2 >= font.text_width("KILLS"):
        d.text(img, "KILLS", lab_x, y + capn - 5, d.GRAY)
    elif w - lab_x - 2 >= font.text_width("HK"):
        d.text(img, "HK", lab_x, y + capn - 5, d.GRAY)
    y += capn + (5 if tall else 3)
    # battleground record
    if rec and y + 5 <= h:
        won, lost = rec
        total = won + lost
        label = f"{won}W {lost}L" if narrow else f"BATTLEGROUNDS {won}W {lost}L"
        if font.text_width(label) > avail:
            label = f"BG {won}-{lost}"
        art.paste(img, art.icon("flag", 7), x0, y - 1)
        d.text(img, label, x0 + 9, y, d.WHITE)
        pct = f"{int(round(100.0 * won / total))}%"
        if x0 + 9 + font.text_width(label) + 4 + font.text_width(pct) <= w - 2:
            d.text(img, pct, w - 2, y, d.GREEN if won * 2 >= total else d.ORANGE, 1, "right")
        y += 7
        if y + 2 <= h:
            bw = avail
            d.rect(img, x0, y, bw, 2, d.scale(d.RED, 0.5))
            d.rect(img, x0, y, int(round(bw * won / float(total) * ctx.k(t, 0.6, 0.8))), 2, d.GREEN)
            y += 5
        if tall:
            for mp in (char.get("bg_maps") or [])[:3]:
                if y + 5 > h - 1:
                    break
                val = f"{mp['won']}-{mp['played'] - mp['won']}"
                d.text(img, val, w - 2, y, d.GRAY, 1, "right")
                ctx.label(img, str(mp.get("name") or "").upper(), x0, y, avail - font.text_width(val) - 4,
                          d.mix(bright, d.WHITE, 0.5), t)
                y += 7
    elif not rec and y + 5 <= h:
        d.text(img, font.fit("NO BATTLEGROUNDS YET", avail), x0, y, d.DIM)
    return img


def _honor_bar(ctx: RenderContext, img: Image.Image, char: Dict[str, Any], x: int, y: int, w: int, h: int,
               t: float, start: float = 0.4) -> None:
    """Honor toward the 25,000 cap, filling in on entry."""
    bright, _ = d.faction_colors(char.get("faction"))
    honor = float(char.get("honor") or 0)
    d.meter(img, x, y, w, h, honor / model.HONOR_CAP, d.scale(bright, 0.7), d.mix(bright, d.GOLD_HI, 0.5),
            ctx.k(t, start, 1.0))


def _rank_block(ctx: RenderContext, img: Image.Image, char: Dict[str, Any], x: int, y: int, scale_: int,
                t: float) -> int:
    """Rank badge, rank number and title; returns the width used."""
    rank = int(char.get("rank") or 0)
    pop = ease_back((t - 0.1) / 0.6) if ctx.animate else 1.0
    size = 9 * scale_
    if rank == 0:  # unranked: crossed swords instead of an empty badge
        sw = art.icon("swords", size)
        if pop < 0.999:
            zs = max(2, int(round(size * max(0.2, min(1.15, pop)))))
            sw = sw.resize((zs, zs), Image.BILINEAR)
        art.paste(img, sw, x + (size - sw.width) // 2, y + (size - sw.height) // 2)
        return size
    if pop < 0.999:
        tile = Image.new("RGB", (size, size), d.BLACK)
        art.rank_insignia(tile, 0, 0, rank, char.get("faction"), scale_)
        zs = max(1, int(round(size * max(0.2, min(1.15, pop)))))
        tile = tile.resize((zs, zs), Image.NEAREST)
        img.paste(tile, (x + (size - zs) // 2, y + (size - zs) // 2))
    else:
        art.rank_insignia(img, x, y, rank, char.get("faction"), scale_)
    if rank >= 10 and ctx.animate:
        d.sparkles(img, x - 2, y - 2, size + 4, size + 4, t, d.GOLD_HI, 4)
        ctx.moving = True
    return size


def _pvp_short(ctx: RenderContext, item: Dict[str, Any], char: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The PvP season screen on a 32-row panel."""
    img = Image.new("RGB", (w, 32), d.BLACK)
    rank = int(char.get("rank") or 0)
    bright, dark = d.faction_colors(char.get("faction"))
    narrow = w < 96
    s = 2 if narrow else 3
    d.vgrad(img, 0, 0, 9 * s + 4, 32, d.scale(dark, 1.2), d.BLACK)
    _rank_block(ctx, img, char, 2, 2 if not narrow else 1, s, t)
    x0 = 9 * s + 6
    avail = w - x0 - 1
    full = model.rank_name(rank, char.get("faction")) or "Unranked"
    title = full if T.width(full, "small") <= avail else (model.rank_name(rank, char.get("faction"), True) or "-")
    ctx.label(img, title, x0, 1, avail, T.metal(art.rank_color(rank)) if rank else d.GRAY, t, font_="small")
    honor = char.get("honor")
    k = ctx.k(t, 0.3, 1.0)
    if honor is not None and ctx.on("honor"):
        shown = model.fmt_thousands(int(float(honor) * k))
        hw = T.draw(img, shown, x0, 10, T.metal(d.WHITE), "num", shadow=d.DIM)
        if not narrow and x0 + hw + 3 + font.text_width("HONOR") <= w:
            d.text(img, "HONOR", x0 + hw + 3, 14, d.GRAY)
    else:
        d.text(img, model.display_name(char).upper(), x0, 10, d.class_color(char.get("class")))
    season = item.get("season")
    if season and season.get("week") and not narrow:
        pw = d.pips(img, x0, 21, season["weeks"], season["week"], 3, 1, bright, d.DIM, model.LEGACY_WEEKS)
        lbl = f"WK{season['week']}"
        if x0 + pw + 3 + font.text_width(lbl) <= w:
            d.text(img, lbl, x0 + pw + 3, 20, d.GRAY)
    elif ctx.on("rank_points") and char.get("weekly_rank_points") is not None:
        cap = char.get("weekly_rank_cap") or item.get("rp_cap")
        if cap:
            d.meter(img, x0, 21, avail, 3, float(char["weekly_rank_points"]) / float(cap), d.scale(d.GOLD, 0.6),
                    d.GOLD_HI, ctx.k(t, 0.6, 0.8))
    elif narrow:
        ctx.label(img, model.display_name(char), x0, 20, avail, d.class_color(char.get("class")), t)
    if honor is not None and ctx.on("honor"):
        _honor_bar(ctx, img, char, x0 if not narrow else 1, 27, (avail if not narrow else w - 2), 3, t)
    return img


def _pvp_tall(ctx: RenderContext, item: Dict[str, Any], char: Dict[str, Any], w: int, t: float) -> Image.Image:
    """The PvP season screen on a 64-row panel."""
    img = Image.new("RGB", (w, 64), d.BLACK)
    rank = int(char.get("rank") or 0)
    bright, dark = d.faction_colors(char.get("faction"))
    narrow = w < 96
    season = item.get("season")
    s = 3 if narrow else 4
    size = 9 * s
    d.ellipse(img, 2 + size / 2, 11 + size / 2, size * 0.62, size * 0.62, d.scale(bright, 0.22))
    # header
    d.hgrad(img, 0, 0, w, 9, d.scale(bright, 0.5), d.scale(dark, 0.5))
    head = "Field of Honor" if not narrow else "PvP"
    right = ""
    if season and season.get("week"):
        right = f"WK {season['week']}/{season['weeks']}"
    if right and T.width(head) + font.text_width(right) + 8 > w:
        head = "PvP"
    T.draw(img, head, 2, 1, d.WHITE, "small", shadow=d.BLACK)
    if right:
        d.text(img, right, w - 2, 2, d.GOLD_HI, 1, "right", d.BLACK)
    _rank_block(ctx, img, char, 2, 11, s, t)
    x0 = size + 6
    avail = w - x0 - 2
    name = model.rank_name(rank, char.get("faction")) if rank else "Unranked"
    if T.width(name, "small") > avail:
        name = model.rank_name(rank, char.get("faction"), True) or "-"
    d.text(img, f"RANK {rank}" if rank else "NO RANK", x0, 12, d.GRAY)
    ctx.label(img, name, x0, 19, avail, T.metal(art.rank_color(rank)) if rank else d.GRAY, t, font_="small")
    ctx.label(img, model.display_name(char), x0, 27, avail, _name_color(char), t, font_="small")
    honor = char.get("honor")
    k = ctx.k(t, 0.3, 1.1)
    y = 34 if not narrow else 49
    if honor is not None and ctx.on("honor"):
        if narrow:
            d.text(img, model.fmt_thousands(int(float(honor) * k)), 2, y, d.WHITE)
            _honor_bar(ctx, img, char, 2, y + 7, w - 4, 3, t)
        else:
            shown = model.fmt_thousands(int(float(honor) * k))
            hw = T.draw(img, shown, x0, y + 2, T.metal(d.WHITE), "num", shadow=d.DIM)
            d.text(img, f"/{model.fmt_thousands(model.HONOR_CAP)}", x0 + hw + 2, y + 6, d.GRAY)
            _honor_bar(ctx, img, char, x0, y + 12, avail, 3, t)
    if not narrow:
        y2 = 52
        if ctx.on("rank_points") and char.get("weekly_rank_points") is not None and \
                (char.get("weekly_rank_cap") or item.get("rp_cap")):
            cap = float(char.get("weekly_rank_cap") or item.get("rp_cap"))
            d.text(img, "WEEK", 2, y2, d.GRAY)
            d.meter(img, 22, y2, w - 24 - 26, 4, float(char["weekly_rank_points"]) / cap, d.scale(d.GOLD, 0.6),
                    d.GOLD_HI, ctx.k(t, 0.7, 0.8))
            d.text(img, f"{int(float(char['weekly_rank_points']) / cap * 100)}%", w - 2, y2, d.GOLD_HI, 1, "right")
            y2 += 7
        if season and season.get("week") and y2 <= 58:
            pw = d.pips(img, 2, y2 + 1, season["weeks"], season["week"], 3, 2, bright, d.DIM, model.LEGACY_WEEKS)
            if season.get("ends_in"):
                d.text(img, font.fit(f"ENDS {model.fmt_duration(season['ends_in'])}", w - pw - 8), w - 2, y2, d.GRAY,
                       1, "right")
        elif char.get("honorable_kills") is not None and y2 <= 58:
            d.text(img, f"{model.fmt_thousands(char['honorable_kills'])} HONORABLE KILLS", 2, y2, d.GRAY)
    return img


# ----------------------------------------------------------------------
# lists: reputation, professions, roster, mail
# ----------------------------------------------------------------------

def list_capacity(w: int, h: int, row_h_short: int = 8, row_h_tall: int = 11) -> int:
    """How many rows of a list screen fit the panel (two columns from 192 px wide)."""
    header, row_h = (10, row_h_tall) if h >= 64 else (8, row_h_short)
    per_column = max(1, (h - header - (1 if h >= 64 else 0)) // row_h)
    return per_column * (2 if w >= 192 else 1)


def _list_frame(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float,
                cell: Callable[[Image.Image, Dict[str, Any], int, bool, float, int], None]) -> Image.Image:
    """Shared layout for list screens (reputation, professions, roster): rows slide in, one
    ``cell`` call per row, split into two columns on wide panels.
    """
    img = Image.new("RGB", (w, h), d.BLACK)
    tall = h >= 64
    header = 10 if tall else 8
    c1, c2 = item.get("colors") or ((112, 52, 190), (24, 96, 200))
    d.hgrad(img, 0, 0, w, header, c1, c2)
    d.hline(img, 0, header - 1, w, d.mix(c1, d.WHITE, 0.3))
    ty = 1
    tx = 2
    char = item.get("char")
    if char and char.get("class"):
        sz = header - 1
        art.paste(img, art.medallion(char.get("class"), sz), 1, 0)
        tx = sz + 3
    right = item.get("right") or ""
    title = item.get("title") or ""
    tfont = "small"
    if right and T.width(title, tfont) + font.text_width(right) + 8 > w - tx:
        right = ""
    ctx.label(img, title, tx, ty if tall else 0, w - tx - 2 - (font.text_width(right) + 4 if right else 0),
              _name_color(char) if char else d.WHITE, t, font_=tfont, shadow=d.BLACK)
    if right:
        d.text(img, right, w - 2, (header - 5) // 2, d.mix(d.WHITE, c2, 0.15), 1, "right")
    rows = item.get("rows") or []
    if not rows:
        d.text(img, item.get("empty", "NO DATA YET"), w // 2, header + (h - header) // 2 - 2, d.GRAY, 1, "center")
        return img
    row_h = item.get("row_h_tall", 11) if tall else item.get("row_h_short", 8)
    per_col = max(1, (h - header - 1) // row_h)
    if not tall:
        per_col = max(1, (h - header) // row_h)
    columns = 2 if w >= 192 and len(rows) > per_col else 1
    col_w = (w - (columns - 1) * 3) // columns
    for index, row in enumerate(rows[:per_col * columns]):
        col, line = divmod(index, per_col)
        x = col * (col_w + 3)
        y = header + (2 if tall else 1) + line * row_h
        dx = 0
        if ctx.animate:
            dx = int(round((1 - ease((t - 0.1 - index * 0.12) / 0.45)) * (col_w + 4)))
            if dx >= col_w:
                continue
        tile = Image.new("RGB", (col_w, row_h - 1), d.BLACK)
        cell(tile, row, col_w, tall, t, index)
        img.paste(tile.crop((0, 0, col_w - dx, tile.height)), (x + dx, y))
    return img


def reputation(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: ``{"title", "right"?, "rows": [rep...], "colors"}``."""

    def cell(tile: Image.Image, rep: Dict[str, Any], cw: int, tall: bool, tt: float, index: int) -> None:
        tier = int(rep.get("standing") or 0)
        color = d.standing_color(tier)
        label = (model.STANDING_NAMES if cw >= 110 or tall else model.STANDING_SHORT)[tier]
        lw = font.text_width(label)
        frac = model.rep_fraction(rep)
        k = ctx.k(tt, 0.5 + index * 0.12, 0.8)
        if tall:
            d.text(tile, label, cw - 2, 1, color, 1, "right")
            ctx.label(tile, rep.get("name", ""), 1, 0, cw - lw - 6, d.WHITE, tt, font_="small")
            d.meter(tile, 1, 8, cw - 3, 2, frac, d.scale(color, 0.7), d.mix(color, d.WHITE, 0.25), k)
        else:
            d.text(tile, label, cw - 2, 0, color, 1, "right")
            ctx.label(tile, str(rep.get("name", "")).upper(), 1, 0, cw - lw - 6, d.WHITE, tt)
            d.meter(tile, 1, 6, cw - 3, 1, frac, d.scale(color, 0.7), d.mix(color, d.WHITE, 0.25), k)
        if tier == model.EXALTED and ctx.animate:
            d.sparkles(tile, 1, 4, cw - 3, (2 if tall else 1) + 3, tt + index, d.GOLD_HI, 3, seed=index + 2)
            ctx.moving = True

    return _list_frame(ctx, item, w, h, t, cell)


def professions(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """The professions screen: one skill bar per profession, gold at the cap."""
    def cell(tile: Image.Image, prof: Dict[str, Any], cw: int, tall: bool, tt: float, index: int) -> None:
        skill, mx = int(prof.get("skill") or 0), int(prof.get("max") or 0)
        value = f"{skill}/{mx}" if mx else str(skill)
        vw = font.text_width(value)
        capped = mx and skill >= mx
        frac = skill / float(mx) if mx else 0.0
        ncol = (150, 200, 255) if prof.get("secondary") else d.WHITE
        k = ctx.k(tt, 0.5 + index * 0.12, 0.8)
        if tall:
            art.paste(tile, art.icon("book", 8), 0, 0)
            d.text(tile, value, cw - 2, 1, d.GOLD if capped else d.WHITE, 1, "right")
            ctx.label(tile, prof.get("name", ""), 10, 0, cw - vw - 15, ncol, tt, font_="small")
            d.meter(tile, 10, 8, cw - 12, 2, frac, (120, 80, 40), (230, 180, 90), k, marker=None)
        else:
            d.text(tile, value, cw - 2, 0, d.GOLD if capped else d.WHITE, 1, "right")
            ctx.label(tile, str(prof.get("name", "")).upper(), 1, 0, cw - vw - 6, ncol, tt)
            d.meter(tile, 1, 6, cw - 3, 1, frac, (120, 80, 40), (230, 180, 90), k)

    return _list_frame(ctx, item, w, h, t, cell)


def roster(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: ``{"title", "rows": [{"char", "rank", "value", "value_color"}]}``."""

    def cell(tile: Image.Image, row: Dict[str, Any], cw: int, tall: bool, tt: float, index: int) -> None:
        char = row["char"]
        cc = d.class_color(char.get("class"))
        x = 1
        _coin_medal(tile, x, 0, int(row.get("rank", index)))
        x += 9
        bright, _ = d.faction_colors(char.get("faction"))
        d.rect(tile, x, 0, 2, 7, bright)
        x += 4
        if cw >= 110 or tall:
            art.paste(tile, art.medallion(char.get("class"), 9 if tall else 7, model.is_max_level(char)), x, 0 if tall else 0)
            x += 11 if tall else 9
        value = str(row.get("value") or "")
        vw = font.text_width(value)
        d.text(tile, value, cw - 2, 1, row.get("value_color") or d.WHITE, 1, "right")
        mail = model.mail_info(char, ctx.now) if ctx.on("mail") else None
        right = cw - 2 - vw - 3
        if mail and cw >= 110 and right - 8 > x + 16:
            art.paste(tile, art.icon("envelope", 9), right - 9, -1)
            right -= 12
        if tall:
            ctx.label(tile, model.display_name(char), x, 0, right - x, _name_color(char), tt, font_="small")
            _xp_section(ctx, tile, char, x, 8, cw - x - 2, 2, tt, 0.4 + index * 0.12)
        else:
            ctx.label(tile, model.display_name(char).upper(), x, 1, right - x, cc, tt)

    return _list_frame(ctx, item, w, h, t, cell)


def _coin_medal(img: Image.Image, x: int, y: int, rank: int) -> None:
    """The 1st/2nd/3rd medal on the roster (gold, silver, copper; grey after that)."""
    base = [d.GOLD, d.SILVER, d.COPPER][rank] if rank < 3 else (64, 70, 86)
    rows = [(2, 4), (1, 5), (0, 6), (0, 6), (0, 6), (1, 5), (2, 4)]
    for j, (a, b) in enumerate(rows):
        d.rect(img, x + a, y + j, b - a + 1, 1, d.mix(base, d.WHITE, 0.35) if j < 2 else base)
    font.draw_text(img, str(rank + 1), x + 3, y + 1, (30, 20, 6) if rank < 3 else d.WHITE, 1, "center")


def mail(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: ``{"rows": [{"char", "count", "unread", "expires_in"}]}``."""
    img = Image.new("RGB", (w, h), d.BLACK)
    tall = h >= 64
    rows = item.get("rows") or []
    esz = (30 if tall else 20) if w >= 96 else 12
    ew, eh = esz, esz
    opened = (not ctx.animate) or t >= 0.6
    bounce = 0
    if ctx.animate and t < 1.6:
        bounce = int(round(abs(math.sin(t * 6)) * (1 - min(1.0, t / 1.6)) * 4))
        ctx.moving = True
    panel_w = ew + 6
    d.vgrad(img, 0, 0, panel_w, h, (50, 36, 8), d.BLACK)
    env = art.icon("envelope", esz)
    if not rows:
        env = Image.eval(env, lambda v: v // 3)
    art.paste(img, env, 3, (h - eh) // 2 - bounce + (0 if opened else 1))
    if rows and ctx.animate:
        d.sparkles(img, 0, 0, panel_w, h // 2, t, d.GOLD_HI, 3)
    x0 = panel_w + 3
    avail = w - x0 - 2
    total = sum(int(r.get("count") or 0) for r in rows)
    head = "Mailbox" if rows else "No new mail"
    T.draw(img, head, x0, 1, T.metal(d.GOLD) if rows else d.GRAY, "small")
    if rows and total:
        d.text(img, str(total), w - 2, 2 if tall else 1, d.WHITE, 1, "right")
    row_h = 10 if tall else 8
    top = 12 if tall else 10
    room = (h - top) // row_h
    for i, row in enumerate(rows[:room]):
        y = top + i * row_h
        k = ctx.k(t, 0.6 + i * 0.15, 0.4)
        if k <= 0.02:
            continue
        dx = int(round((1 - k) * 20))
        char = row["char"]
        cc = d.class_color(char.get("class"))
        count = str(row.get("count") or ("NEW" if row.get("unread") else ""))
        exp = row.get("expires_in")
        exp_txt = ""
        if exp is not None and avail >= 70:
            exp_txt = model.fmt_duration(exp)
        right = w - 2
        if exp_txt:
            ec = d.RED if exp < 3 * 86400 else d.GRAY
            d.text(img, exp_txt, right, y, ec, 1, "right")
            right -= font.text_width(exp_txt) + 4
        d.text(img, count, right, y, d.WHITE, 1, "right")
        right -= font.text_width(count) + 4
        if tall:
            ctx.label(img, model.display_name(char), x0 + dx, y, max(4, right - x0 - dx), _name_color(char), t,
                      font_="small")
        else:
            ctx.label(img, model.display_name(char).upper(), x0 + dx, y, max(4, right - x0 - dx), cc, t)
    if not rows:
        d.text(img, font.fit("ALL CAUGHT UP", avail), x0, (h // 2) + 1, d.DIM)
    return img


# ----------------------------------------------------------------------
# S8 gear
# ----------------------------------------------------------------------

QUALITY_ORDER = ("legendary", "epic", "rare", "uncommon", "common", "poor")


def _gem(img: Image.Image, x: int, y: int, color: RGB) -> None:
    """A 5x5 cut gem in an item-quality colour."""
    hi = d.mix(color, d.WHITE, 0.55)
    lo = d.scale(color, 0.6)
    for j, (a0, a1) in enumerate(((1, 3), (0, 4), (0, 4), (1, 3), (2, 2))):
        d.rect(img, x + a0, y + j, a1 - a0 + 1, 1, color if j else hi)
    d.rect(img, x + 1, y + 1, 1, 1, hi)
    d.rect(img, x + 3, y + 2, 1, 2, lo)


def _gems(img: Image.Image, quality: Dict[str, int], x: int, y: int, max_w: int) -> int:
    """Coloured gem counts per item quality (epic, rare...); returns the width drawn."""
    cursor = x
    for q in QUALITY_ORDER:
        n = int(quality.get(q, 0) or 0)
        if not n:
            continue
        label = str(n)
        need = 6 + font.text_width(label)
        if cursor + need > x + max_w:
            break
        _gem(img, cursor, y, d.lift(d.QUALITY_COLORS[q], 150))
        d.text(img, label, cursor + 6, y, d.mix(d.QUALITY_COLORS[q], d.WHITE, 0.35))
        cursor += need + 4
    return cursor - x


def _dur_color(frac: float) -> RGB:
    """Red under 25%, yellow under 60%, else green."""
    return d.RED if frac < 0.25 else (d.YELLOW if frac < 0.6 else d.GREEN)


def _quality_bar(ctx: RenderContext, img: Image.Image, quality: Dict[str, int], x: int, y: int, w: int, h: int,
                 t: float) -> None:
    """A bar split by how many items of each quality are worn."""
    total = sum(int(v or 0) for v in quality.values())
    if not total or w < 8:
        return
    fill = int(round(w * ctx.k(t, 0.5, 0.8)))
    cx = x
    for q in QUALITY_ORDER:
        n = int(quality.get(q, 0) or 0)
        if not n:
            continue
        seg = min(int(round(w * n / total)), x + w - cx)
        vis = max(0, min(seg, x + fill - cx))
        if vis:
            d.rect(img, cx, y, vis, h, d.scale(d.lift(d.QUALITY_COLORS[q], 150), 0.85))
            if seg > 1:
                d.rect(img, cx + seg - 1, y, 1, h, d.BLACK)
        cx += seg


def gear(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """The gear screen: item level, quality mix and the most worn items (with official icons
    when downloaded).
    """
    both = pair(ctx, gear, item, w, h, t)
    if both is not None:
        return both
    char = item["char"]
    img = Image.new("RGB", (w, h), d.BLACK)
    tall = h >= 64
    narrow = w < 96
    quality = char.get("gear_quality") or {}
    worn = [x for x in (char.get("worn") or []) if x.get("max")] if ctx.on("durability") else []
    ilvl = char.get("ilvl") if ctx.on("item_level") else None
    k = ctx.k(t, 0.2, 0.9)
    worst = worn[0]["cur"] / float(worn[0]["max"]) if worn else (
        (int(char["durability"]) / 100.0) if ctx.on("durability") and char.get("durability") is not None else None)
    if tall:
        _faction_head(img, char, 0, 0, w, 10)
        ctx.label(img, model.full_name(char) if not narrow else model.display_name(char), 2, 2,
                  w - 4 - (font.text_width("GEAR") + 4 if not narrow else 0), _name_color(char), t, font_="small",
                  shadow=d.BLACK)
        if not narrow:
            d.text(img, "GEAR", w - 2, 3, d.mix(d.WHITE, d.GOLD, 0.3), 1, "right")
        y = 13
    else:
        y = 1
        pw = 0 if narrow else 26
        if pw:
            d.vgrad(img, 0, 0, pw, 32, (40, 44, 56), d.BLACK)
            first = worn[0] if worn else None
            q = d.lift(d.QUALITY_COLORS.get((first or {}).get("quality") or "common", d.WHITE), 150)
            official = art.item_icon(first.get("item_id"), 22, q) if first else None
            if official is not None:
                art.paste(img, official, 2, 5)
            else:
                art.paste(img, art.icon("anvil" if worst is not None and worst < 0.6 else "gem", 20), 3, 6)
            d.rect(img, pw - 1, 0, 1, 32, d.DIM)
        x0 = pw + 3 if pw else 2
        ctx.label(img, model.full_name(char) if not narrow else model.display_name(char), x0, 1, w - x0 - 2,
                  _name_color(char), t, font_="small")
        y = 10
    x0 = (29 if not narrow else 2) if not tall else 2
    avail = w - x0 - 2
    # item level (companion only) and the quality mix
    gx = x0
    if ilvl:
        iw = T.draw(img, str(int(round(int(ilvl) * k))), x0, y, T.metal(d.mix(d.QUALITY_COLORS["epic"], d.WHITE, 0.35)),
                    "num", shadow=d.scale(d.QUALITY_COLORS["epic"], 0.3))
        d.text(img, "ILVL", x0 + iw + 2, y + 4, d.GRAY)
        gx = x0 + iw + 2 + font.text_width("ILVL") + 5
        gy = y + 4
    else:
        gy = y + (1 if tall else 0)
    _gems(img, quality, gx, gy, w - gx - 2)
    y += 12 if ilvl else 9
    # the most worn items
    rows = 4 if tall else 1
    shown = 0
    for wi in worn[:rows]:
        if y + 6 > h - (4 if tall else 3):
            break
        frac = wi["cur"] / float(wi["max"])
        col = _dur_color(frac)
        if frac < 0.25 and ctx.animate:
            col = d.mix(d.RED, d.scale(d.RED, 0.4), 0.5 + 0.5 * math.sin(t * 5))
            ctx.moving = True
        val = f"{wi['cur']}/{wi['max']}" if not narrow else f"{int(round(frac * 100))}%"
        qcol = d.lift(d.QUALITY_COLORS.get(wi.get("quality") or "common", d.WHITE), 150)
        official = art.item_icon(wi.get("item_id"), 8, qcol) if tall else None
        if official is not None:
            art.paste(img, official, x0, y - 1)
            lx = x0 + 10
        elif shown == 0:
            art.paste(img, art.icon("anvil", 7), x0, y - 1)
            lx = x0 + 9
        else:
            lx = x0 + 9
        vw = d.text(img, val, w - 2, y, col, 1, "right")
        slot_col = d.mix(d.QUALITY_COLORS.get(wi.get("quality") or "common", d.WHITE), d.WHITE, 0.4)
        if tall and not narrow and wi.get("name"):
            label = f"{wi['slot'].upper()}"
            sw = d.text(img, label, lx, y, slot_col)
            ctx.label(img, str(wi["name"]).upper(), lx + sw + 4, y, w - 2 - vw - 4 - (lx + sw + 4), d.GRAY, t)
        else:
            ctx.label(img, str(wi["slot"]).upper(), lx, y, w - 2 - vw - 4 - lx, slot_col, t)
        bar_w = w - 2 - lx
        d.meter(img, lx, y + 6, bar_w, 1, frac, d.scale(col, 0.7), col, ctx.k(t, 0.5 + shown * 0.12, 0.7))
        y += 9 if tall else 8
        shown += 1
    if not shown and worst is not None and y + 6 <= h:
        _durability(img, char, x0, y - 1)
        y += 9
    if char.get("bags_free") is not None and y + 7 <= h - (3 if tall else 0):
        free = int(char["bags_free"])
        art.paste(img, art.icon("bag", 7), x0, y - 1)
        d.text(img, f"{free} FREE", x0 + 9, y, d.RED if free <= 2 else d.WHITE)
    _quality_bar(ctx, img, quality, x0, h - 2, avail, 2, t)
    return img


# ----------------------------------------------------------------------
# S9 legacy
# ----------------------------------------------------------------------

def legacy(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: ``{"earned", "rows": [{"char", "spent"}]}``."""
    img = Image.new("RGB", (w, h), d.BLACK)
    tall = h >= 64
    earned = item.get("earned")
    d.vgrad(img, 0, 0, w, h, (6, 34, 34), d.BLACK)
    if ctx.animate:
        d.sparkles(img, 0, 0, w, h, t, d.LEGACY, 6)
        ctx.moving = True
    art.paste(img, art.icon("star", 14 if tall else 8), 2, 1)
    x0 = 19 if tall else 12
    T.draw(img, "Legacy", x0, 2 if tall else 1, T.metal(d.LEGACY), "small")
    if earned is not None:
        k = ctx.k(t, 0.2, 1.0)
        shown = str(int(round(int(earned) * k)))
        y = 11 if tall else 9
        f = "big" if tall else "num"
        nw = T.draw(img, shown, x0 if tall else 2, y, T.metal(d.GOLD_HI), f, shadow=d.scale(d.GOLD, 0.25))
        d.text(img, f"/{model.LEGACY_TOTAL}", (x0 if tall else 2) + nw + 2, y + T.cap(f) - 5, d.GRAY)
        d.meter(img, 2, y + T.cap(f) + 3, w - 4, 3 if tall else 2, int(earned) / model.LEGACY_TOTAL,
                d.scale(d.LEGACY, 0.6), d.GOLD_HI, ctx.k(t, 0.4, 1.0))
    rows = item.get("rows") or []
    y = (34 if tall else 25) if earned is not None else 10
    row_h = 7
    for i, row in enumerate(rows):
        if y + 6 > h:
            break
        char = row["char"]
        spent = row.get("spent")
        val = f"{spent}/{model.LEGACY_SPEND_CAP}"
        d.text(img, val, w - 2, y, d.LEGACY, 1, "right")
        ctx.label(img, model.display_name(char), 2, y, w - 8 - font.text_width(val), d.class_color(char.get("class")), t)
        y += row_h
    return img


# ----------------------------------------------------------------------
# pairing: the code the LEDForeverSync desktop app asks for
# ----------------------------------------------------------------------

def pairing(ctx: RenderContext, info: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``info``: ``{"code", "address", "devices", "error"}`` from the receiver."""
    img = Image.new("RGB", (w, h), d.BLACK)
    tall = h >= 64
    d.vgrad(img, 0, 0, w, h, (10, 22, 44), d.BLACK)
    code, devices, error = info.get("code"), info.get("devices") or [], info.get("error")
    title = "Pair another PC" if devices else "Pair your PC"
    tf = "bold" if tall else "small"
    if T.width(title, tf) > w - 4:
        title, tf = ("Pair PC", "small")
    y = 3 if tall else 1
    T.draw(img, title, w // 2, y, T.metal(d.GOLD), tf, "center", shadow=d.scale(d.GOLD, 0.2))
    y += T.cap(tf) + (5 if tall else 3)
    if error:
        msg = error.upper() if T.width(error.upper(), "small") <= w - 4 else "PORT BUSY"
        T.draw(img, msg, w // 2, y + 2, d.ORANGE, "small", "center")
        return img
    if code:
        shown = f"{code[:3]} {code[3:]}"
        f = "big" if tall and T.width(shown, "big") <= w - 8 else "num"
        k = ctx.k(t, 0.1, 0.6)
        T.draw(img, shown, w // 2, y + int(round((1 - k) * 4)), T.metal(d.GOLD_HI), f, "center",
               shadow=d.scale(d.GOLD, 0.25))
        y += T.cap(f) + (6 if tall else 4)
    else:
        T.draw(img, "Wait a minute", w // 2, y + 2, d.ORANGE, "small", "center")
        y += T.cap("small") + 8
    lines: List[str] = []
    if tall:
        lines = (["Enter it in the", "LEDForeverSync app"] if T.width("LEDForeverSync app", "small") <= w - 4
                 else ["Type it in", "the PC app"])
    for line in lines:
        if y + T.cap("small") > h - 9:
            break
        T.draw(img, T.fit(line, w - 4), w // 2, y, d.WHITE, "small", "center")
        y += T.cap("small") + 3
    address = str(info.get("address") or "")
    if address.endswith(":5771"):
        address = address[:-5]
    if address:
        T.draw(img, T.fit(address, w - 4), w // 2, h - T.cap("small") - (3 if tall else 1), d.GRAY, "small",
               "center")
    return img


# ----------------------------------------------------------------------
# alerts: ding, rank up, exalted, new mail, fully rested
# ----------------------------------------------------------------------

ALERT_TITLES = {"ding": "DING!", "rank": "RANK UP!", "exalted": "EXALTED!", "mail": "NEW MAIL!",
                "rested": "FULLY RESTED"}


def alert(ctx: RenderContext, item: Dict[str, Any], w: int, h: int, t: float) -> Image.Image:
    """``item``: an event from :func:`model.detect_events` plus ``char``."""
    img = Image.new("RGB", (w, h), d.BLACK)
    char = item.get("char") or {}
    kind = item.get("kind", "ding")
    tall = h >= 64
    cc = d.class_color(char.get("class"))
    bright, dark = d.faction_colors(char.get("faction"))
    tt = t if ctx.animate else 2.0
    if ctx.animate:
        ctx.moving = True
    c1, c2 = {
        "ding": (d.GOLD, (120, 70, 0)), "rank": (bright, dark), "exalted": ((180, 120, 255), (40, 10, 70)),
        "mail": (d.GOLD_HI, (60, 40, 0)), "rested": (d.ICE, (10, 30, 80)),
    }.get(kind, (d.GOLD, (60, 40, 0)))
    pic = 0
    if w >= 192 or (not tall and w >= 128):
        pic = 40 if tall else 26
    d.rays(img, pic, 0, w - pic, h, pic + (w - pic) / 2, h * 0.42, tt * 0.5 if ctx.animate else 0.3, c1, c2)
    if kind in ("ding", "rank"):
        d.confetti(img, pic, 0, w - pic, h, tt, [d.GOLD, d.WHITE, cc, bright])
    elif kind == "exalted":
        d.sparkles(img, pic, 0, w - pic, h, tt, (220, 180, 255), 10)
    if pic:
        _emblem_panel(ctx, img, char, 0, 0, pic, h, pic - 4, t)
    x0, cw = pic, w - pic
    cx = x0 + cw // 2
    title = ALERT_TITLES.get(kind, "!")
    if kind == "ding" and item.get("max"):
        title = "MAX LEVEL!"
    pop = ease_back(tt / 0.5) if ctx.animate else 1.0
    big = 3 if tall and font.text_width(title, 3) <= cw - 6 else 2
    if font.text_width(title, big) > cw - 4:
        big = 1
    ty = 4 if tall else 1
    if pop < 0.999:
        tw, th = font.text_width(title, big), font.text_height(big)
        tile = Image.new("RGB", (tw + 2, th + 2), d.BLACK)
        mask = Image.new("L", tile.size, 0)
        d.text(tile, title, 1, 1, lambda r, hh: d.mix(d.GOLD_HI, c1, r / max(1, hh - 1)), big, "left", d.BLACK)
        font.draw_text(mask, title, 1, 1, 255, big, "left", 255)
        zw = max(1, int(round(tile.width * max(0.2, pop))))
        zh = max(1, int(round(tile.height * max(0.2, pop))))
        tile, mask = tile.resize((zw, zh), Image.NEAREST), mask.resize((zw, zh), Image.NEAREST)
        img.paste(tile, (cx - zw // 2, ty + (th + 2 - zh) // 2), mask)
    else:
        d.text(img, title, cx, ty + 1, lambda r, hh: d.mix(d.GOLD_HI, c1, r / max(1, hh - 1)), big, "center", d.BLACK)
    y = ty + font.text_height(big) + (5 if tall else 3)
    line1, line2 = _alert_lines(item, char)
    if kind == "rank" and tall:
        s = 2
        sz = 9 * s
        zoom = ease_back((tt - 0.3) / 0.6) if ctx.animate else 1.0
        if zoom > 0.05:
            tile = Image.new("RGB", (sz, sz), d.BLACK)
            art.rank_insignia(tile, 0, 0, int(item.get("rank") or 0), char.get("faction"), s)
            zs = max(1, int(round(sz * min(1.2, zoom))))
            tile = tile.resize((zs, zs), Image.NEAREST)
            img.paste(tile, (cx - zs // 2, y))
        y += sz + 2
    elif kind == "mail" and tall:
        bounce = int(round(abs(math.sin(tt * 5)) * 3)) if ctx.animate else 0
        art.paste(img, art.icon("envelope", 20), cx - 10, y - 2 - bounce)
        y += 20
    elif kind == "rested" and tall:
        art.paste(img, art.icon("moon", 14), cx - 7, y)
        _zzz(ctx, img, cx + 8, y - 2, tt)
        y += 16
    if line1:
        if kind == "ding" and tall:
            lw = font.text_width(line1, 2)
            if lw <= cw - 4:
                d.text(img, line1, cx, y, d.WHITE, 2, "center", d.BLACK)
                y += 12
            else:
                ctx.label(img, line1, cx, y, cw - 4, d.WHITE, t, "center", d.BLACK)
                y += 7
        else:
            ctx.label(img, line1, cx, y, cw - 4, d.WHITE, t, "center", d.BLACK)
            y += 7
    if line2 and y + 5 <= h:
        ctx.label(img, line2, cx, y, cw - 4, cc, t, "center", d.BLACK)
    return img


def _alert_lines(item: Dict[str, Any], char: Dict[str, Any]) -> Tuple[str, str]:
    """The two text lines of a celebration, e.g. "DING!" / "LEVEL 37"."""
    kind = item.get("kind")
    name = model.full_name(char)
    if kind == "ding":
        return f"LEVEL {item.get('level')}", name
    if kind == "rank":
        return model.rank_name(item.get("rank"), char.get("faction")).upper(), name
    if kind == "exalted":
        return str(item.get("rep") or "").upper(), name
    if kind == "mail":
        n = int(item.get("count") or 0)
        return (f"{n} WAITING" if n else "IN YOUR MAILBOX"), name
    if kind == "rested":
        return name, "TIME TO QUEST"
    return name, ""


# ----------------------------------------------------------------------
# Vegas ticker entries
# ----------------------------------------------------------------------

def _vegas_scale(height: int) -> int:
    """Pixel scale for ticker cards: 1 on 32-row panels, 2 on 64-row panels."""
    return max(1, int(height) // 32)


def vegas_entry(ctx: RenderContext, char: Dict[str, Any], height: int) -> Image.Image:
    """One ticker item: emblem, name, level, rested, gold, mail and rank, at natural width."""
    scale_ = _vegas_scale(height)
    cc = d.class_color(char.get("class"))
    name = model.full_name(char)
    info = _race_class(char, False) if ctx.on("race_class") else ""
    probe = Image.new("RGB", (400, 32))
    still = RenderContext(ctx.now, False, ctx.fields, ctx.well_rested)
    include = ("mail", "gold", "rested", "rank", "ilvl", "hk")
    chips_w = _chips(still, probe, char, 0, 22, 400, 99.0, include)
    top_w = T.width(name, "small")
    mid_w = T.width(_level_text(char, 1.0), "num") + 4 + T.width(info, "small")
    inner = max(top_w, mid_w, chips_w, 50)
    x0 = 31
    w = x0 + inner + 6
    img = Image.new("RGB", (w, 32), d.BLACK)
    _emblem_panel(still, img, char, 0, 0, 28, 32, 26, 99.0)
    T.draw(img, name, x0, 1, _name_color(char), "small")
    lw = _level(img, char, x0, 10, 1.0)
    if info:
        T.draw(img, info, x0 + lw + 4, 10, d.mix(cc, d.WHITE, 0.55), "small")
    _chips(still, img, char, x0, 22, inner, 99.0, include)
    _xp_section(still, img, char, x0, 29, inner, 3, 99.0)
    d.rect(img, w - 2, 4, 1, 24, d.DIM)
    if scale_ > 1:
        img = img.resize((img.width * scale_, img.height * scale_), Image.NEAREST)
    out = Image.new("RGB", (img.width, height), d.BLACK)
    out.paste(img, (0, (height - img.height) // 2))
    return out


def vegas_title(height: int, label: str = "MY HEROES") -> Image.Image:
    """The ticker's title card (``label``, e.g. "MY HEROES")."""
    scale_ = _vegas_scale(height)
    f = "bold"
    star = 12
    w = T.width(label, f) + star + 10
    img = Image.new("RGB", (w, 32), d.BLACK)
    y = (32 - T.cap(f)) // 2
    art.paste(img, art.icon("star", star), 2, (32 - star) // 2)
    T.draw(img, label, star + 5, y, T.metal(d.GOLD), f, shadow=d.scale(d.GOLD, 0.25))
    if scale_ > 1:
        img = img.resize((img.width * scale_, 32 * scale_), Image.NEAREST)
    out = Image.new("RGB", (img.width, height), d.BLACK)
    out.paste(img, (0, (height - img.height) // 2))
    return out


FLEX_HEIGHT.update({reputation, professions, roster})
