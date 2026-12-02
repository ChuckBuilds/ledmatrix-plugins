"""Pure data logic for the WoW: Forever plugin -- no PIL, no network.

Two sources describe a character:

* the **Battle.net profile API** (``profile-forever-{region}``): level,
  class, race, faction, guild, item level, reputations, professions, and
  -- if Blizzard serves it for Forever -- a PvP summary;
* the **companion addon**, pushed by the desktop sync agent: everything the
  API never has -- XP within the level, rested XP and whether the character
  is resting, gold, mail, honor and rank points, durability, bag space, zone.

:func:`merge` folds both (and the user's manual entry) into one flat
character dict that the renderers read. Every field is optional; a screen
leaves out whatever is missing.

WoW: Forever facts used here (from Blizzard's launch notes and guides,
November 2026): level cap 60, 14 PvP ranks reset each season, Honor capped
at 25,000, a 10-week Field of Honor journey with Legacy Points at weeks 4, 7
and 10, 65 Legacy Points to earn and 16 to spend per character, and the
*Well Rested* Legacy perk (+4% rested rate and pool per rank, 5 ranks).
"""

import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

MAX_LEVEL = 60
HONOR_CAP = 25000
LEGACY_TOTAL = 65
LEGACY_SPEND_CAP = 16
SEASON_WEEKS = 10
LEGACY_WEEKS = (4, 7, 10)
#: Rested XP: 5% of a level per 8 hours in an inn or city (a quarter of that
#: in the open world), capped at 150% of a level.
RESTED_RATE_PER_8H = 0.05
RESTED_OUTSIDE_FACTOR = 0.25
RESTED_CAP = 1.5
WELL_RESTED_PER_RANK = 0.04

STANDING_NAMES = ("HATED", "HOSTILE", "UNFRIENDLY", "NEUTRAL", "FRIENDLY", "HONORED", "REVERED", "EXALTED")
STANDING_SHORT = ("HATED", "HOSTL", "UNFR", "NEUT", "FRND", "HONR", "REVR", "EXALT")
EXALTED = 7

RANK_NAMES = {
    "horde": ("", "Scout", "Grunt", "Sergeant", "Senior Sergeant", "First Sergeant", "Stone Guard",
              "Blood Guard", "Legionnaire", "Centurion", "Champion", "Lieutenant General", "General",
              "Warlord", "High Warlord"),
    "alliance": ("", "Private", "Corporal", "Sergeant", "Master Sergeant", "Sergeant Major", "Knight",
                 "Knight-Lieutenant", "Knight-Captain", "Knight-Champion", "Lieutenant Commander",
                 "Commander", "Marshal", "Field Marshal", "Grand Marshal"),
}
RANK_SHORT = {
    "horde": ("", "SCT", "GRT", "SGT", "SSG", "FSG", "SG", "BG", "LEG", "CEN", "CHP", "LTG", "GEN", "WL", "HWL"),
    "alliance": ("", "PVT", "CPL", "SGT", "MSG", "SGM", "KNT", "KLT", "KCP", "KCH", "LTC", "CMD", "MAR", "FM", "GM"),
}

CLASS_IDS = {1: "warrior", 2: "paladin", 3: "hunter", 4: "rogue", 5: "priest", 6: "deathknight",
             7: "shaman", 8: "mage", 9: "warlock", 10: "monk", 11: "druid", 12: "demonhunter", 13: "evoker"}
RACE_IDS = {1: "human", 2: "orc", 3: "dwarf", 4: "nightelf", 5: "undead", 6: "tauren", 7: "gnome",
            8: "troll", 9: "goblin", 10: "bloodelf", 11: "draenei"}
RACE_NAMES = {"human": "Human", "orc": "Orc", "dwarf": "Dwarf", "nightelf": "Night Elf", "undead": "Undead",
              "tauren": "Tauren", "gnome": "Gnome", "troll": "Troll", "goblin": "Goblin",
              "bloodelf": "Blood Elf", "draenei": "Draenei"}
#: XP needed to finish each level (1-59), as in the original 2019 Classic
#: client. Used only when the companion addon hasn't reported ``xp_max``: the
#: Battle.net profile gives XP into the level (``experience``) but not the
#: size of the level. The companion's own figure always wins.
XP_TO_LEVEL = (0, 400, 900, 1400, 2100, 2800, 3600, 4500, 5400, 6500, 7600, 8800, 10100, 11400, 12900, 14400,
               16000, 17700, 19400, 21300, 23200, 25200, 27300, 29400, 31700, 34000, 36400, 38900, 41400, 44300,
               47400, 50800, 54500, 58600, 62800, 67100, 71600, 76100, 80800, 85700, 90700, 95800, 101000, 106300,
               111800, 117500, 123200, 129100, 135100, 141200, 147500, 153900, 160400, 167100, 173900, 180800,
               187900, 195000, 202300, 209800)

#: Equipment slot names as the gear screen prints them.
SLOT_NAMES = {"HEAD": "Head", "NECK": "Neck", "SHOULDER": "Shoulders", "SHIRT": "Shirt", "CHEST": "Chest",
              "WAIST": "Waist", "LEGS": "Legs", "FEET": "Feet", "WRIST": "Wrists", "HANDS": "Hands",
              "FINGER_1": "Ring", "FINGER_2": "Ring", "TRINKET_1": "Trinket", "TRINKET_2": "Trinket",
              "BACK": "Back", "MAIN_HAND": "Main hand", "OFF_HAND": "Off hand", "RANGED": "Ranged",
              "TABARD": "Tabard"}

RULESETS = {"normal": "NORMAL", "pvp": "PVP", "rp": "RP", "roleplay": "RP", "hardcore": "HC"}


# ----------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------

def slug(value: Any) -> str:
    """``"Night Elf"`` -> ``"nightelf"``; ``"ROGUE"`` -> ``"rogue"``."""
    return re.sub(r"[^a-z]", "", str(value or "").lower())


def char_key(name: Any, surname: Any = "") -> str:
    """The id of a character across sources: ``thrak-ironhide`` (lowercase, realmless)."""
    parts = [re.sub(r"\s+", "", str(p or "").strip().lower()) for p in (name, surname)]
    return "-".join(p for p in parts if p)


def split_full_name(full: Any) -> Tuple[str, str]:
    """``"Thrak Ironhide"`` (or ``"Thrak-Ironhide"``) -> ``("Thrak", "Ironhide")``."""
    s = str(full or "").strip()
    for sep in (" ", "-"):
        if sep in s:
            first, rest = s.split(sep, 1)
            return first.strip(), rest.strip()
    return s, ""


def _num(value: Any, default: Optional[float] = None) -> Optional[float]:
    """A finite number from anything (numbers, numeric strings), else ``default``. Booleans are not numbers."""
    try:
        if value is None or isinstance(value, bool):
            return default
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: Optional[int] = None) -> Optional[int]:
    """``_num`` truncated to an int, else ``default``."""
    f = _num(value)
    return default if f is None else int(f)


def _name(obj: Any) -> str:
    """Blizzard objects carry ``{"name": ...}`` (sometimes localised dicts)."""
    if isinstance(obj, dict):
        name = obj.get("name")
        if isinstance(name, dict):
            return str(name.get("en_US") or next(iter(name.values()), "") or "")
        return str(name or obj.get("type") or "")
    return str(obj or "")


def fmt_thousands(n: Any) -> str:
    """``18432`` -> ``"18.4K"``; ``2_500_000`` -> ``"2.5M"``; small numbers with separators."""
    v = _num(n, 0.0) or 0.0
    if abs(v) >= 1_000_000:
        return f"{v / 1_000_000:.1f}M".replace(".0M", "M")
    if abs(v) >= 10_000:
        return f"{v / 1000:.1f}K".replace(".0K", "K")
    return f"{int(v):,}"


def money_parts(copper: Any) -> Tuple[int, int, int]:
    """Copper -> ``(gold, silver, copper)``."""
    c = max(0, _int(copper, 0) or 0)
    return c // 10000, (c // 100) % 100, c % 100


def fmt_gold(copper: Any, short: bool = False) -> str:
    """``80629`` -> ``"8G 6S 29C"`` (``short``: ``"8G"``; under 1g: ``"6S 29C"``)."""
    g, s, c = money_parts(copper)
    if short:
        if g:
            return f"{fmt_thousands(g)}G"
        return f"{s}S" if s else f"{c}C"
    parts = []
    if g:
        parts.append(f"{fmt_thousands(g)}G")
    if g or s:
        parts.append(f"{s}S")
    if not g:
        parts.append(f"{c}C")
    return " ".join(parts)


def fmt_duration(seconds: Any) -> str:
    """``187000`` -> ``"2D 4H"``; ``3000`` -> ``"50M"``; ``0`` -> ``"NOW"``."""
    s = max(0, int(_num(seconds, 0) or 0))
    if s < 60:
        return "NOW"
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}D {h}H" if h else f"{d}D"
    if h:
        return f"{h}H {m}M" if m and h < 10 else f"{h}H"
    return f"{m}M"


def fmt_ago(seconds: Any) -> str:
    """Seconds since something -> ``"JUST NOW"`` or ``"5M AGO"``."""
    s = max(0, int(_num(seconds, 0) or 0))
    return "JUST NOW" if s < 120 else f"{fmt_duration(s)} AGO"


# ----------------------------------------------------------------------
# ranks and standings
# ----------------------------------------------------------------------

def rank_name(rank: Any, faction: Any = "horde", short: bool = False) -> str:
    """PvP rank number (1-14) -> its faction's title, e.g. ``"Sergeant"`` or short ``"SGT"``."""
    r = max(0, min(14, _int(rank, 0) or 0))
    table = (RANK_SHORT if short else RANK_NAMES).get(slug(faction), RANK_SHORT["horde"] if short else RANK_NAMES["horde"])
    return table[r] if r else ("" if short else "Unranked")


def standing_tier(value: Any) -> int:
    """A Blizzard standing (tier index, or a name like ``"Honored"``) as 0-7."""
    if isinstance(value, str):
        up = value.strip().upper()
        if up in STANDING_NAMES:
            return STANDING_NAMES.index(up)
    n = _int(value)
    if n is None:
        return 3
    return max(0, min(7, n))


# ----------------------------------------------------------------------
# normalising the Battle.net payloads
# ----------------------------------------------------------------------

def normalize_api(summary: Optional[Dict[str, Any]], equipment: Optional[Dict[str, Any]] = None,
                  reputations: Optional[Dict[str, Any]] = None, professions: Optional[Dict[str, Any]] = None,
                  pvp: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Battle.net profile responses -> the fields this plugin draws.

    Tolerant by design: the Forever API is undocumented, so every field is
    looked up defensively and anything unrecognised is ignored.
    """
    out: Dict[str, Any] = {}
    if isinstance(summary, dict):
        name = str(summary.get("name") or "")
        surname = str(summary.get("surname") or "")
        if name and not surname and " " in name:
            name, surname = split_full_name(name)
        out["name"], out["surname"] = name, surname
        level = _int(summary.get("level"))
        if level is not None:
            out["level"] = level
        cls = summary.get("character_class") or summary.get("class") or {}
        if isinstance(cls, dict) and _int(cls.get("id")):
            out["class_id"] = _int(cls.get("id"))
        out["class"] = CLASS_IDS.get(_int((cls or {}).get("id") if isinstance(cls, dict) else None, -1) or -1) \
            or slug(_name(cls))
        race = summary.get("race") or {}
        out["race"] = RACE_IDS.get(_int((race or {}).get("id") if isinstance(race, dict) else None, -1) or -1) \
            or slug(_name(race))
        faction = summary.get("faction") or {}
        out["faction"] = slug((faction.get("type") if isinstance(faction, dict) else faction) or "")
        ruleset = summary.get("ruleset")
        if ruleset:
            out["ruleset"] = slug(ruleset.get("type") or _name(ruleset)) if isinstance(ruleset, dict) else slug(ruleset)
        guild = summary.get("guild")
        if guild:
            out["guild"] = _name(guild)
        for key in ("equipped_item_level", "average_item_level"):
            ilvl = _int(summary.get(key))
            if ilvl:
                out["ilvl"] = ilvl
                break
        ach = _int(summary.get("achievement_points"))
        if ach is not None:
            out["achievement_points"] = ach
        last = _num(summary.get("last_login_timestamp"))
        if last:
            out["last_login"] = last / 1000.0 if last > 1e11 else last
        xp = _int(summary.get("experience"))
        if xp is not None:
            out["xp_total"] = xp
            # Forever's ``experience`` is XP into the current level.
            if level and 0 < level < MAX_LEVEL and 0 <= xp < XP_TO_LEVEL[level]:
                out["xp"], out["xp_max"], out["xp_level"] = xp, XP_TO_LEVEL[level], level
        title = summary.get("active_title")
        if isinstance(title, dict):
            out["title"] = str(title.get("display_string") or _name(title))
        legacy = summary.get("legacy") or summary.get("legacy_points")
        if isinstance(legacy, dict):
            spent = _int(legacy.get("spent") or legacy.get("points_spent"))
            if spent is not None:
                out["legacy_spent"] = spent
        elif _int(legacy) is not None:
            out["legacy_spent"] = _int(legacy)

    if isinstance(equipment, dict):
        items = equipment.get("equipped_items") or []
        lowest = None
        qualities: List[str] = []
        levels: List[int] = []
        worn: List[Dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            q = item.get("quality")
            qualities.append(slug(q.get("type") if isinstance(q, dict) else q))
            lvl = item.get("level")
            lv = _int(lvl.get("value") if isinstance(lvl, dict) else lvl)
            slot = item.get("slot") or {}
            slot_type = str(slot.get("type") if isinstance(slot, dict) else slot).upper()
            if lv and slot_type not in ("SHIRT", "TABARD"):
                levels.append(lv)
            dur = item.get("durability")
            if isinstance(dur, dict):
                cur = _num(dur.get("value"))
                mx = _num(dur.get("max"))
                if mx is None:
                    m = re.search(r"(\d+)\s*/\s*(\d+)", str(dur.get("display_string") or ""))
                    if m:
                        cur, mx = float(m.group(1)), float(m.group(2))
                if cur is not None and mx:
                    pct = cur / mx
                    media = item.get("media") if isinstance(item.get("media"), dict) else (item.get("item") or {})
                    worn.append({"item_id": _int((media or {}).get("id")),
                                 "slot": SLOT_NAMES.get(slot_type, slot_type.replace("_", " ").title()),
                                 "name": str(item.get("name") or ""), "cur": int(cur), "max": int(mx),
                                 "quality": slug(q.get("type") if isinstance(q, dict) else q)})
                    lowest = pct if lowest is None else min(lowest, pct)
        if lowest is not None:
            out["durability"] = round(lowest * 100)
        if qualities:
            out["gear_quality"] = {q: qualities.count(q) for q in set(qualities) if q}
        if worn:
            worn.sort(key=lambda w: (w["cur"] / float(w["max"]), w["slot"]))
            out["worn"] = worn[:4]
        if levels and "ilvl" not in out:
            out["ilvl"] = round(sum(levels) / len(levels))

    if isinstance(reputations, dict):
        reps = []
        for entry in reputations.get("reputations") or []:
            if not isinstance(entry, dict):
                continue
            standing = entry.get("standing") or {}
            label = str(standing.get("name") or "").upper()
            tier = standing_tier(label if label in STANDING_NAMES else standing.get("tier"))
            reps.append({
                "name": _name(entry.get("faction")),
                "standing": tier,
                "value": _int(standing.get("value"), 0),
                "max": _int(standing.get("max"), 0),
            })
        if reps:
            out["reps"] = reps

    if isinstance(professions, dict):
        profs = []
        for group, secondary in (("primaries", False), ("secondaries", True)):
            for entry in professions.get(group) or []:
                if not isinstance(entry, dict):
                    continue
                skill = _int(entry.get("skill_points"))
                mx = _int(entry.get("max_skill_points"))
                tiers = entry.get("tiers") or []
                if skill is None and tiers:
                    last = tiers[-1] if isinstance(tiers[-1], dict) else {}
                    skill, mx = _int(last.get("skill_points")), _int(last.get("max_skill_points"))
                name = _name(entry.get("profession"))
                if name and skill is not None:
                    profs.append({"name": name, "skill": skill, "max": mx or skill, "secondary": secondary})
        if profs:
            out["professions"] = profs

    if isinstance(pvp, dict):
        for key in ("honor", "honor_points", "honor_currency"):
            v = _int(pvp.get(key))
            if v is not None:
                out["honor"] = v
                break
        rank = pvp.get("pvp_rank") or pvp.get("rank") or pvp.get("honor_rank")
        if isinstance(rank, dict):
            rank = rank.get("rank") or rank.get("level") or rank.get("id")
        if _int(rank) is not None:
            out["rank"] = _int(rank)
        hk = _int(pvp.get("honorable_kills"))
        if hk is not None:
            out["honorable_kills"] = hk
        rp = _int(pvp.get("rank_points"))
        if rp is not None:
            out["rank_points"] = rp
        played = won = 0
        maps = []
        for entry in pvp.get("pvp_map_statistics") or []:
            if not isinstance(entry, dict):
                continue
            st = entry.get("match_statistics") or {}
            p, wn = _int(st.get("played"), 0) or 0, _int(st.get("won"), 0) or 0
            played, won = played + p, won + wn
            maps.append({"name": _name(entry.get("world_map")), "played": p, "won": wn})
        if played:
            out["bg_played"], out["bg_won"] = played, won
            out["bg_maps"] = sorted(maps, key=lambda m: -m["played"])[:4]
    return out


# ----------------------------------------------------------------------
# normalising the companion addon's data
# ----------------------------------------------------------------------

_COMPANION_NUMBERS = ("level", "xp", "xp_max", "rested", "money", "honor", "rank", "rank_points",
                      "rank_progress", "weekly_rank_points", "weekly_rank_cap", "durability", "bags_free",
                      "bags_total", "logout_at", "updated_at", "legacy_spent", "honorable_kills", "played",
                      "ilvl")


#: Caps on what one companion record may hold, so a malformed or hostile file
#: can't bloat the cache or the screens.
MAX_TEXT = 64
MAX_REPS = 100
MAX_PROFESSIONS = 20
MAX_WORN = 4


def _text(value: Any) -> str:
    """A display string: printable characters only, at most :data:`MAX_TEXT` long."""
    return "".join(ch for ch in str(value or "") if ch.isprintable())[:MAX_TEXT]


def normalize_companion(entry: Dict[str, Any]) -> Dict[str, Any]:
    """One character from the addon (via the app, MQTT or a file) -> this plugin's fields.

    This is the one gate companion data passes before the screens use it: every
    field is type-checked and converted here, unknown fields are dropped, and
    strings and lists are capped. Renderers can therefore trust the types.
    """
    if not isinstance(entry, dict):
        return {}
    name = _text(entry.get("name"))
    surname = _text(entry.get("surname"))
    if name and not surname:
        name, surname = split_full_name(name)
    out: Dict[str, Any] = {"name": name, "surname": surname}
    for key in ("faction", "race", "class", "ruleset"):
        if entry.get(key):
            out[key] = slug(_text(entry[key]))
    for key in ("guild", "zone", "watched_rep", "title"):
        if entry.get(key):
            out[key] = _text(entry[key])
    for key in _COMPANION_NUMBERS:
        v = _num(entry.get(key))
        if v is not None:
            out[key] = v if key == "rank_progress" else int(v)
    if "resting" in entry:
        out["resting"] = bool(entry.get("resting"))
    mail = entry.get("mail")
    if isinstance(mail, dict):
        out["mail"] = {
            "count": max(0, _int(mail.get("count"), 0) or 0),
            "unread": bool(mail.get("unread") or mail.get("new")),
            "expires_at": _num(mail.get("expires_at")),
            "checked_at": _num(mail.get("checked_at")),
        }
    reps = entry.get("reps")
    if isinstance(reps, list):
        out["reps"] = [{"name": _text(r.get("name")), "standing": standing_tier(r.get("standing")),
                        "value": _int(r.get("value"), 0), "max": _int(r.get("max"), 0)}
                       for r in reps[:MAX_REPS] if isinstance(r, dict) and r.get("name")]
    profs = entry.get("professions")
    if isinstance(profs, list):
        out["professions"] = [{"name": _text(p.get("name")), "skill": _int(p.get("skill"), 0),
                               "max": _int(p.get("max"), 0) or _int(p.get("skill"), 0),
                               "secondary": bool(p.get("secondary"))}
                              for p in profs[:MAX_PROFESSIONS] if isinstance(p, dict) and p.get("name")]
    worn = entry.get("worn")
    if isinstance(worn, list):
        # The most worn items (lowest durability first). ``icon`` is the game's icon
        # file number: the plugin downloads that icon from Blizzard's public server.
        items = []
        for w in worn[:MAX_WORN]:
            if not isinstance(w, dict):
                continue
            cur, mx = _int(w.get("cur")), _int(w.get("max"))
            if cur is None or not mx or mx <= 0:
                continue
            item = {"slot": _text(w.get("slot")), "name": _text(w.get("name")), "cur": max(0, min(cur, mx)),
                    "max": mx, "quality": slug(_text(w.get("quality")))}
            for key in ("item_id", "icon"):
                n = _int(w.get(key))
                if n and n > 0:
                    item[key] = n
            items.append(item)
        if items:
            out["worn"] = items
    return out


# ----------------------------------------------------------------------
# merging
# ----------------------------------------------------------------------

#: Fields that change while playing: the newer source wins.
_LIVE_FIELDS = ("level", "ilvl", "guild", "reps", "professions", "durability", "worn", "honor", "rank",
                "rank_points")


def merge(api: Optional[Dict[str, Any]], companion: Optional[Dict[str, Any]],
          manual: Optional[Dict[str, Any]] = None, api_at: Optional[float] = None,
          companion_at: Optional[float] = None) -> Dict[str, Any]:
    """One character from every source. The companion is newer when it says so."""
    api = api or {}
    companion = companion or {}
    manual = manual or {}
    char: Dict[str, Any] = {}
    char.update(api)
    newer = (companion_at or 0) >= (api_at or 0)
    for key, value in companion.items():
        if value in (None, "", [], {}):
            continue
        if key in _LIVE_FIELDS and key in api and not newer:
            continue
        if key == "honorable_kills" and isinstance(api.get(key), (int, float)) and isinstance(value, (int, float)):
            value = max(value, api[key])  # the addon's lifetime count can read 0 where the API has it
        char[key] = value
    name = manual.get("name") or char.get("name") or ""
    surname = manual.get("surname") or char.get("surname") or ""
    char["name"], char["surname"] = str(name), str(surname)
    char["key"] = char_key(name, surname)
    if manual.get("nickname"):
        char["nickname"] = str(manual["nickname"])
    if char.get("xp_level") is not None and char.get("xp_level") != char.get("level") \
            and "xp_max" not in companion:
        for key in ("xp", "xp_max", "xp_level"):
            char.pop(key, None)
    char.setdefault("faction", "")
    char["sources"] = {"api": api_at if api else None, "companion": companion_at if companion else None}
    return char


def display_name(char: Dict[str, Any]) -> str:
    """The short name for tight spots: nickname, else first name."""
    return str(char.get("nickname") or char.get("name") or "?")


def full_name(char: Dict[str, Any]) -> str:
    """Nickname, else ``"Name Surname"``."""
    if char.get("nickname"):
        return str(char["nickname"])
    return " ".join(p for p in (char.get("name"), char.get("surname")) if p) or "?"


def last_seen(char: Dict[str, Any]) -> Optional[float]:
    """When the character was last played: logout, last addon save, or the API's last login."""
    stamps = [_num(char.get(k)) for k in ("logout_at", "updated_at", "last_login")]
    stamps = [s for s in stamps if s]
    return max(stamps) if stamps else None


def bg_record(char: Dict[str, Any]) -> Optional[Tuple[int, int]]:
    """``(won, lost)`` across every battleground, from the API's PvP summary."""
    played = _int(char.get("bg_played"))
    if not played:
        return None
    won = _int(char.get("bg_won"), 0) or 0
    return won, max(0, played - won)


def is_max_level(char: Dict[str, Any]) -> bool:
    """Level 60 (XP bars show full, rested XP no longer applies)."""
    return (_int(char.get("level"), 0) or 0) >= MAX_LEVEL


def xp_fraction(char: Dict[str, Any]) -> Optional[float]:
    """How far through the level (0-1), or None if unknown; 1 at max level."""
    xp, mx = _num(char.get("xp")), _num(char.get("xp_max"))
    if is_max_level(char):
        return 1.0
    if xp is None or not mx:
        return None
    return max(0.0, min(1.0, xp / mx))


def rested_now(char: Dict[str, Any], now: float, well_rested_rank: int = 0) -> Optional[Dict[str, Any]]:
    """Rested XP projected to ``now`` from the logout snapshot.

    Returns ``{"rested", "frac", "cap_frac", "full_in", "full", "growing"}``:
    rested XP in points and as a fraction of the level, the cap as a fraction,
    seconds until the pool is full, and whether it is still growing (only
    offline characters accrue; one logged in now is not projected).
    """
    if is_max_level(char):
        return None
    mx = _num(char.get("xp_max"))
    rested = _num(char.get("rested"))
    if not mx or rested is None:
        return None
    bonus = 1.0 + WELL_RESTED_PER_RANK * max(0, min(5, int(well_rested_rank or 0)))
    cap = mx * RESTED_CAP * bonus
    xp = _num(char.get("xp"), 0.0) or 0.0
    # The pool cannot outgrow what is left of the next level and a half.
    rate = mx * RESTED_RATE_PER_8H * bonus / (8 * 3600.0)
    if not char.get("resting"):
        rate *= RESTED_OUTSIDE_FACTOR
    since = _num(char.get("logout_at"))
    growing = since is not None and since <= now
    projected = rested
    if growing:
        projected = min(cap, rested + rate * (now - float(since)))
    full_in = 0.0 if projected >= cap else ((cap - projected) / rate if rate > 0 else None)
    return {
        "rested": projected, "frac": projected / mx, "cap_frac": cap / mx, "xp_frac": xp / mx,
        "full_in": full_in, "full": projected >= cap - 1, "growing": growing,
        "bubbles": int(projected / mx * 20),
    }


def mail_info(char: Dict[str, Any], now: float) -> Optional[Dict[str, Any]]:
    """Mail to show for ``char``: count, unread flag and days until the first item expires; None if no mail."""
    mail = char.get("mail")
    if not isinstance(mail, dict):
        return None
    count = int(mail.get("count") or 0)
    if count <= 0 and not mail.get("unread"):
        return None
    exp = _num(mail.get("expires_at"))
    return {"count": count, "unread": bool(mail.get("unread")),
            "expires_in": (exp - now) if exp else None}


def season_progress(start: Optional[str], now: float, weeks: int = SEASON_WEEKS) -> Optional[Dict[str, Any]]:
    """Which Field of Honor week it is, from the configured season start (YYYY-MM-DD)."""
    if not start:
        return None
    try:
        begin = datetime.strptime(str(start), "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    if now < begin:
        return {"week": 0, "weeks": weeks, "ends_in": None, "starts_in": begin - now}
    elapsed = now - begin
    week = int(elapsed // (7 * 86400)) + 1
    end = begin + weeks * 7 * 86400
    if week > weeks:
        return {"week": weeks, "weeks": weeks, "ends_in": 0.0, "over": True}
    return {"week": week, "weeks": weeks, "ends_in": end - now,
            "week_ends_in": begin + week * 7 * 86400 - now}


def rep_list(char: Dict[str, Any], watchlist: Sequence[str] = (), limit: int = 6,
             use_watched: bool = True) -> List[Dict[str, Any]]:
    """The reputations to show: the watchlist in order, else the watched one, else the best."""
    reps = [r for r in (char.get("reps") or []) if r.get("name")]
    if not reps:
        return []
    by_name = {r["name"].lower(): r for r in reps}
    chosen: List[Dict[str, Any]] = []
    for want in watchlist or ():
        w = str(want).strip().lower()
        hit = by_name.get(w) or next((r for n, r in by_name.items() if w and w in n), None)
        if hit and hit not in chosen:
            chosen.append(hit)
    if not chosen and use_watched and char.get("watched_rep"):
        hit = by_name.get(str(char["watched_rep"]).lower())
        if hit:
            chosen.append(hit)
    if len(chosen) < limit and not watchlist:
        rest = sorted((r for r in reps if r not in chosen),
                      key=lambda r: (-r["standing"], -(r["value"] / r["max"] if r.get("max") else 0)))
        chosen.extend(rest[:limit - len(chosen)])
    return chosen[:limit]


def rep_fraction(rep: Dict[str, Any]) -> float:
    """Progress through the current reputation standing (0-1); exalted is full."""
    if rep.get("standing") == EXALTED:
        return 1.0
    mx = rep.get("max") or 0
    return max(0.0, min(1.0, (rep.get("value") or 0) / mx)) if mx else 0.0


ROSTER_SORTS = {
    "level": lambda c: (-(c.get("level") or 0), -(xp_fraction(c) or 0)),
    "item_level": lambda c: (-(c.get("ilvl") or 0), -(c.get("level") or 0)),
    "gold": lambda c: (-(c.get("money") or 0),),
    "honor": lambda c: (-(c.get("rank") or 0), -(c.get("honor") or 0)),
    "rested": lambda c: (-(c.get("_rested_frac") or 0),),
}


def sort_roster(chars: Iterable[Dict[str, Any]], by: str, now: float, well_rested: int = 0) -> List[Dict[str, Any]]:
    """Characters sorted for the roster screen by ``by`` (level, item_level, gold, honor or rested)."""
    rows = []
    for c in chars:
        r = rested_now(c, now, well_rested)
        rows.append(dict(c, _rested_frac=(r or {}).get("frac", 0)))
    return sorted(rows, key=ROSTER_SORTS.get(by, ROSTER_SORTS["level"]))


# ----------------------------------------------------------------------
# change detection -> celebration alerts
# ----------------------------------------------------------------------

def snapshot(chars: Iterable[Dict[str, Any]], now: float, well_rested: int = 0) -> Dict[str, Dict[str, Any]]:
    """What's compared between updates to detect celebrations: level, rank, standings, mail, rested."""
    snap = {}
    for c in chars:
        r = rested_now(c, now, well_rested)
        mail = c.get("mail") or {}
        snap[c["key"]] = {
            "level": c.get("level"),
            "rank": c.get("rank"),
            "exalted": sorted(r_["name"] for r_ in c.get("reps") or [] if r_.get("standing") == EXALTED),
            "mail": int(mail.get("count") or 0) if isinstance(mail, dict) else 0,
            "unread": bool(mail.get("unread")) if isinstance(mail, dict) else False,
            "rested_full": bool(r and r["full"]),
        }
    return snap


def detect_events(before: Optional[Dict[str, Dict[str, Any]]], after: Dict[str, Dict[str, Any]],
                  now: float, enabled: Dict[str, bool]) -> List[Dict[str, Any]]:
    """What changed since the last snapshot, as alerts. Nothing on the first load."""
    if before is None:
        return []
    events: List[Dict[str, Any]] = []
    for key, cur in after.items():
        old = before.get(key)
        if old is None:
            continue
        lv_old, lv_new = _int(old.get("level")), _int(cur.get("level"))
        if enabled.get("level_up", True) and lv_old and lv_new and lv_new > lv_old:
            events.append({"kind": "ding", "key": f"ding:{key}:{lv_new}", "char": key, "level": lv_new,
                           "max": lv_new >= MAX_LEVEL, "detected_at": now})
        rk_old, rk_new = _int(old.get("rank"), 0) or 0, _int(cur.get("rank"), 0) or 0
        if enabled.get("rank_up", True) and rk_new > rk_old:
            events.append({"kind": "rank", "key": f"rank:{key}:{rk_new}", "char": key, "rank": rk_new,
                           "detected_at": now})
        if enabled.get("exalted", True):
            for name in sorted(set(cur.get("exalted") or []) - set(old.get("exalted") or [])):
                events.append({"kind": "exalted", "key": f"exalted:{key}:{name}", "char": key, "rep": name,
                               "detected_at": now})
        if enabled.get("mail", True) and (cur.get("mail", 0) > old.get("mail", 0)
                                          or (cur.get("unread") and not old.get("unread"))):
            events.append({"kind": "mail", "key": f"mail:{key}:{int(now // 600)}", "char": key,
                           "count": cur.get("mail", 0), "detected_at": now})
        if enabled.get("rested_full", True) and cur.get("rested_full") and not old.get("rested_full"):
            events.append({"kind": "rested", "key": f"rested:{key}:{int(now // 86400)}", "char": key,
                           "detected_at": now})
    return events


class AlertQueue:
    """Celebrations waiting for the panel: each shown once, spaced apart, dropped when stale."""

    PRIORITY = {"ding": 0, "rank": 1, "exalted": 2, "mail": 3, "rested": 4}

    def __init__(self, min_gap: float = 20.0, max_age: float = 6 * 3600.0, max_len: int = 12):
        """``min_gap``: seconds between celebrations; ``max_age``: older ones are dropped unseen;
        ``max_len``: queue cap.
        """
        self.min_gap = float(min_gap)
        self.max_age = float(max_age)
        self.max_len = int(max_len)
        self.pending: List[Dict[str, Any]] = []
        self.seen_keys: List[str] = []
        self.last_shown_at = 0.0
        self.current: Optional[Dict[str, Any]] = None

    def add(self, alerts: Iterable[Dict[str, Any]]) -> int:
        """Queue new celebrations, skipping any already queued or shown. Returns how many were added."""
        added = 0
        for alert in alerts or []:
            key = alert.get("key")
            if not key or key in self.seen_keys or any(a.get("key") == key for a in self.pending):
                continue
            self.pending.append(alert)
            added += 1
        self.pending.sort(key=lambda a: (self.PRIORITY.get(a.get("kind"), 9), a.get("detected_at", 0)))
        del self.pending[self.max_len:]
        return added

    def expire(self, now: float) -> None:
        """Drop queued celebrations older than ``max_age`` (nobody wants a stale DING!)."""
        self.pending = [a for a in self.pending if now - a.get("detected_at", now) <= self.max_age]

    def can_show(self, now: float) -> bool:
        """One is showing, or one is due and the gap since the last has passed."""
        if self.current is not None:
            return True
        self.expire(now)
        return bool(self.pending) and now - self.last_shown_at >= self.min_gap

    def take(self, now: float) -> Optional[Dict[str, Any]]:
        """The celebration to show now (the current one, or the next due), or None."""
        if self.current is not None:
            return self.current
        if not self.can_show(now):
            return None
        alert = self.pending.pop(0)
        self.seen_keys.append(alert["key"])
        del self.seen_keys[:-200]
        self.current = dict(alert, shown_at=now)
        self.last_shown_at = now
        return self.current

    def finish(self) -> None:
        """The current celebration is done; the next may follow after ``min_gap``."""
        self.current = None


