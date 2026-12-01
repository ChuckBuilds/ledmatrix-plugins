"""WoW: Forever rendering contracts: every screen, at every harness size plus
odd ones, animated and still, at several moments: the frame is exactly the
panel size and drawing never raises. Also: glyphs stay 1-bit, frames are
deterministic, and sparse characters (API-only, companion-only) still draw."""

import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wowf_art as art  # noqa: E402
import wowf_draw as d  # noqa: E402
import wowf_model as model  # noqa: E402
import wowf_render as render  # noqa: E402
from PIL import Image  # noqa: E402

with open(os.path.join(HERE, "test", "fixtures", "raw_payloads.json"), encoding="utf-8") as fh:
    RAW = json.load(fh)
NOW = RAW["sync_payload"]["generated_at"] + 25 * 60
CHARS = [model.merge({}, model.normalize_companion(c), None, None, NOW) for c in RAW["sync_payload"]["characters"]]
THRAK, ZULI, BRANNOC, ELIRA = CHARS
API_ONLY = model.merge(model.normalize_api(RAW["summary"]), None, None, NOW, None)
BARE = model.merge({}, {"name": "Lone", "surname": ""}, None)

SIZES = [(64, 32), (128, 32), (64, 64), (96, 48), (128, 64), (256, 32), (128, 96), (256, 128),
         (192, 32), (192, 64), (320, 32), (256, 64), (384, 192)]
MOMENTS = [0.0, 0.3, 0.9, 2.5, 99.0]


def ctx(animate=False):
    return render.RenderContext(now=NOW, animate=animate, status="SYNCED 25M AGO", right="1/4")


def items():
    season = model.season_progress("2026-11-04", NOW)
    roster = [{"char": c, "rank": i, "value": f"LV{c['level']}", "value_color": d.GOLD} for i, c in enumerate(CHARS)]
    return {
        "card_max": (render.character, {"char": THRAK}),
        "card_leveling": (render.character, {"char": ZULI}),
        "card_alliance": (render.character, {"char": ELIRA}),
        "card_api_only": (render.character, {"char": API_ONLY}),
        "card_bare": (render.character, {"char": BARE}),
        "rested": (render.rested, {"char": ZULI, "pair": {"char": ELIRA}}),
        "rested_outdoors": (render.rested, {"char": BRANNOC}),
        "pvp": (render.pvp, {"char": THRAK, "season": season, "pair": {"char": ZULI, "season": season}}),
        "pvp_no_season": (render.pvp, {"char": ELIRA, "season": None}),
        "reputation": (render.reputation, {"title": "THRAK IRONHIDE", "right": "REP", "rows": THRAK["reps"]}),
        "reputation_empty": (render.reputation, {"title": "X", "rows": []}),
        "professions": (render.professions, {"title": "ZULI", "rows": ZULI["professions"]}),
        "gear": (render.gear, {"char": THRAK, "pair": {"char": BRANNOC}}),
        "gear_api": (render.gear, {"char": model.merge(model.normalize_api(RAW["summary"], RAW["equipment"]), None)}),
        "mail": (render.mail, {"rows": [dict(model.mail_info(THRAK, NOW), char=THRAK),
                                        dict(model.mail_info(BRANNOC, NOW), char=BRANNOC)]}),
        "mail_empty": (render.mail, {"rows": []}),
        "roster": (render.roster, {"title": "ROSTER", "right": "BY LEVEL", "rows": roster}),
        "legacy": (render.legacy, {"earned": 23, "rows": [{"char": c, "spent": c["legacy_spent"]} for c in CHARS]}),
        "alert_ding": (render.alert, {"kind": "ding", "level": 38, "char": ZULI}),
        "alert_max": (render.alert, {"kind": "ding", "level": 60, "max": True, "char": THRAK}),
        "alert_rank": (render.alert, {"kind": "rank", "rank": 12, "char": THRAK}),
        "alert_exalted": (render.alert, {"kind": "exalted", "rep": "Frostwolf Clan", "char": THRAK}),
        "alert_mail": (render.alert, {"kind": "mail", "count": 3, "char": BRANNOC}),
        "alert_rested": (render.alert, {"kind": "rested", "char": ELIRA}),
    }


@pytest.mark.parametrize("name", sorted(items()))
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_every_screen_fills_every_panel_without_raising(name, size):
    fn, item = items()[name]
    for animate in (False, True):
        for t in MOMENTS if animate else (99.0,):
            frame = render.render_frame(fn, ctx(animate), item, size[0], size[1], t, "TITLE", d.GOLD)
            assert frame.size == size
            assert frame.mode == "RGB"


def test_static_frames_are_deterministic():
    fn, item = items()["card_max"]
    a = render.render_frame(fn, ctx(), item, 128, 64)
    b = render.render_frame(fn, ctx(), item, 128, 64)
    assert a.tobytes() == b.tobytes()
    assert a.getbbox() is not None


def test_fields_can_hide_gold():
    fn, item = items()["card_leveling"]
    shown = render.render_frame(fn, ctx(), item, 128, 32)
    c = ctx()
    c.fields["gold"] = False
    hidden = render.render_frame(fn, c, item, 128, 32)
    assert shown.tobytes() != hidden.tobytes()


def test_every_class_faction_and_rank_has_art():
    img = Image.new("RGB", (40, 40))
    for cls in list(art.EMBLEMS) + ["unknown", None]:
        assert art.emblem(cls, 16).getbbox() is not None, cls
    for faction in ("horde", "alliance", None):
        assert art.crest(faction, 16).getbbox() is not None
    for rank in range(15):
        size = art.rank_insignia(img, 0, 0, rank, "horde", 3)
        assert size[0] >= 27 and size[1] >= 27


def test_vegas_entries():
    c = ctx()
    for char in CHARS + [API_ONLY, BARE]:
        for h in (32, 64):
            card = render.vegas_entry(c, char, h)
            assert card.height == h and card.width > 40
    assert render.vegas_title(32).height == 32


def test_api_only_character_draws_pvp_record_and_worn_gear():
    live = RAW["forever_live"]
    char = model.normalize_api(live["summary"], live["equipment"], live["reputations"], live["professions"],
                               live["pvp_summary"])
    char["key"] = "zuli-moonfang"
    ctx = render.RenderContext(now=char["last_login"] + 3600, animate=False)
    for w, h in ((64, 32), (128, 32), (128, 64), (192, 32)):
        for fn in (render.character, render.pvp, render.gear):
            img = render.render_frame(fn, ctx, {"char": char}, w, h)
            assert img.size == (w, h)
            assert img.getbbox() is not None
    assert "4H" not in render._seen_text(ctx, char) and render._seen_text(ctx, char).startswith("SEEN")


def test_official_class_icon_replaces_the_drawn_medallion():
    import base64
    import io
    import wowf_art as art
    buf = io.BytesIO()
    Image.new("RGB", (56, 56), (200, 30, 30)).save(buf, "PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    drawn = art.medallion("mage", 26)
    try:
        assert art.set_official("class", "mage", data) is True
        assert art.set_official("class", "mage", data) is False  # already known
        official = art.medallion("mage", 26)
        assert official.size == (26, 26)
        assert official.getpixel((13, 13))[0] > 150  # the icon's red, inside our frame
        assert official.tobytes() != drawn.tobytes()
        assert art.item_icon(3732, 8) is None
        assert art.set_official("item", 3732, data) and art.item_icon(3732, 8).size == (8, 8)
        assert art.set_official("class", "rogue", "not-an-image") is False
    finally:
        art.clear_official()
    assert art.medallion("mage", 26).tobytes() == drawn.tobytes()
