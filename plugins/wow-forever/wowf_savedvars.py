"""Read WoW SavedVariables files -- safely -- into companion state.

Used on the Pi, where the LEDForeverSync desktop app sends the raw files
(see :mod:`wowf_receiver`), and by the ``companion/wowf_sync.py`` agent.

* ``LEDForeverSync.lua`` -- the companion addon's own data (XP, rested XP,
  resting, gold, mail, honor, rank, reputations, professions, durability,
  bag space, zone);
* ``TradeSkillMaster.lua`` -- a fallback many players already have: gold,
  class, professions and mail expiry.

The Lua is tokenised and read as data by a small reader written for this:
nothing is ever executed, and only ``Name = value`` assignments of strings,
numbers, booleans and tables are accepted. That is exactly the subset WoW
writes for SavedVariables. Anything else (a function call, an expression,
a ``return``) is a ``ValueError``, and the file is skipped.

The input may come over the network from a paired PC, so the reader is
written to stay cheap on hostile text: tokenising is a single forward pass
(linear time), and table nesting is capped at :data:`MAX_DEPTH`.
"""

import re
from typing import Any, Dict, Iterable, List, Tuple

ADDON_FILE = "LEDForeverSync.lua"
TSM_FILE = "TradeSkillMaster.lua"
#: TSM's realm names (lowercased) -> the ruleset shown on the panel.
RULESETS = {"pvp": "pvp", "normal": "normal", "rp": "rp", "roleplay": "rp", "hardcore": "hardcore"}
#: WoW's own files nest 4-6 levels deep; anything past this is not a SavedVariables file.
MAX_DEPTH = 40

#: One token at the current position. Long brackets (``--[[ ]]`` comments and
#: ``[[ ]]`` strings) are not in here: :class:`LuaReader` finds their end with
#: ``str.find``, because a lazy ``.*?`` regex rescans to the end of the text
#: for every unclosed bracket, which turns a hostile file quadratic.
_TOKEN = re.compile(r"""
    (?P<ws>\s+|--[^\n]*)
  | (?P<str>"(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*')  # WoW writes a newline as \ + newline
  | (?P<num>-?0[xX][0-9a-fA-F]+|-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|-?(?:inf|nan))
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>[{}\[\]=,;])
""", re.X)
_DECIMAL_ESCAPE = re.compile(r"[0-9]{1,3}")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'", "a": "\a", "b": "\b", "f": "\f",
            "v": "\v", "\n": "\n"}


def _unescape(s: str) -> str:
    """A Lua string token's value: quotes removed, escapes (``\\n``, ``\\"``, ``\\65``) decoded."""
    if s.startswith("[["):
        return s[2:-2]
    body = s[1:-1]
    out, i = [], 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if "0" <= nxt <= "9":
                # Match in place (pattern.match with a start offset): slicing
                # body[i + 1:] here would copy the rest of the string for every
                # escape, which is quadratic on a string made of escapes.
                m = _DECIMAL_ESCAPE.match(body, i + 1)
                out.append(chr(int(m.group(0)) % 256))
                i += 1 + len(m.group(0))
                continue
            out.append(_ESCAPES.get(nxt, nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


class LuaReader:
    """Parses ``Name = <table/value>`` assignments; tables become dicts or lists."""

    def __init__(self, text: str):
        """Tokenise ``text`` in one forward pass. Raises ValueError at the first thing that isn't Lua data."""
        self.tokens: List[Tuple[str, str]] = []
        pos, end = 0, len(text)
        while pos < end:
            if text.startswith("--[[", pos) or text.startswith("[[", pos):
                comment = text.startswith("--", pos)
                close = text.find("]]", pos + (4 if comment else 2))
                if close < 0:
                    raise ValueError(f"unclosed long bracket at {pos}")
                if not comment:
                    self.tokens.append(("str", text[pos:close + 2]))
                pos = close + 2
                continue
            m = _TOKEN.match(text, pos)
            if m is None:
                raise ValueError(f"unexpected text at {pos}: {text[pos:pos + 20]!r}")
            pos = m.end()
            if m.lastgroup != "ws":
                self.tokens.append((m.lastgroup, m.group(0)))
        self.i = 0       # the next token to read
        self.depth = 0   # tables currently open

    def _peek(self) -> Tuple[str, str]:
        """The next token without consuming it; ``("eof", "")`` at the end."""
        return self.tokens[self.i] if self.i < len(self.tokens) else ("eof", "")

    def _next(self) -> Tuple[str, str]:
        """Consume and return the next token."""
        tok = self._peek()
        self.i += 1
        return tok

    def _expect(self, value: str) -> None:
        """Consume the next token, which must be ``value``."""
        kind, v = self._next()
        if v != value:
            raise ValueError(f"expected {value!r}, got {v!r}")

    def assignments(self) -> Dict[str, Any]:
        """Every top-level ``Name = value`` in the file, as a dict."""
        out = {}
        while self._peek()[0] != "eof":
            kind, name = self._next()
            if kind != "name":
                raise ValueError(f"expected a variable name, got {name!r}")
            self._expect("=")
            out[name] = self.value()
        return out

    def value(self) -> Any:
        """One value: string, number (``inf``/``nan`` become None), true/false/nil, or a table."""
        kind, v = self._next()
        if kind == "str":
            return _unescape(v)
        if kind == "num":
            low = v.lower()
            if "inf" in low or "nan" in low:
                return None
            if low.lstrip("-").startswith("0x"):
                return int(v, 16)
            f = float(v)
            return int(f) if f.is_integer() and "." not in v and "e" not in low else f
        if kind == "name":
            return {"true": True, "false": False, "nil": None}.get(v, v)
        if v == "{":
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise ValueError("tables nested too deeply")
            try:
                return self._table()
            finally:
                self.depth -= 1
        raise ValueError(f"unexpected {v!r}")

    def _table(self) -> Any:
        """The rest of a ``{ ... }`` table: a list if its keys are exactly 1..n, else a dict.

        Handles the three Lua field forms: ``[key] = v``, ``name = v`` and a bare
        ``v`` (the next array index).
        """
        items: Dict[Any, Any] = {}
        index = 1
        while True:
            kind, v = self._peek()
            if v == "}":
                self.i += 1
                break
            if v == "[":
                self.i += 1
                key = self.value()
                if isinstance(key, (dict, list)):
                    raise ValueError("a table can't be a key")  # legal Lua, never in SavedVariables
                self._expect("]")
                self._expect("=")
                items[key] = self.value()
            elif kind == "name" and self.i + 1 < len(self.tokens) and self.tokens[self.i + 1][1] == "=":
                self.i += 2
                items[v] = self.value()
            else:
                items[index] = self.value()
                index += 1
            if self._peek()[1] in (",", ";"):
                self.i += 1
        if items and all(isinstance(k, int) for k in items) and sorted(items) == list(range(1, len(items) + 1)):
            return [items[k] for k in range(1, len(items) + 1)]
        return items


def split_name(full: str) -> Tuple[str, str]:
    """``"Thrak Ironhide"`` or ``"Thrak-Ironhide"`` -> ``("Thrak", "Ironhide")``; one word -> surname ``""``."""
    full = (full or "").strip()
    for sep in (" ", "-"):
        if sep in full:
            a, b = full.split(sep, 1)
            return a.strip(), b.strip()
    return full, ""


def _worn(items: Any) -> List[Dict[str, Any]]:
    """The addon's most-worn items, keeping only well-formed entries."""
    out: List[Dict[str, Any]] = []
    for it in items if isinstance(items, list) else ():
        if not isinstance(it, dict):
            continue
        cur, mx = it.get("cur"), it.get("max")
        if not isinstance(cur, (int, float)) or not isinstance(mx, (int, float)) or mx <= 0:
            continue
        w: Dict[str, Any] = {"slot": str(it.get("slot") or ""), "name": str(it.get("name") or ""),
                             "cur": int(cur), "max": int(mx), "quality": str(it.get("quality") or "")}
        for key in ("item_id", "icon"):
            if isinstance(it.get(key), (int, float)) and it[key] > 0:
                w[key] = int(it[key])
        out.append(w)
    return out[:4]


def from_addon(db: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """The addon's ``LEDForeverSyncDB`` -> ``({"name surname": fields}, account fields)``.

    Field values are passed on as the addon wrote them; the plugin checks each
    one's type in :func:`wowf_model.normalize_companion` before using it.
    """
    chars: Dict[str, Dict[str, Any]] = {}
    for full, entry in (db.get("characters") or {}).items():
        if not isinstance(entry, dict):
            continue
        name, surname = entry.get("name") or "", entry.get("surname") or ""
        if not surname:
            name, surname = split_name(name or str(full))
        name, surname = name or "", surname or ""
        entry = dict(entry, name=name, surname=surname)
        # Older addon builds saved 0 for values the game hadn't loaded yet.
        for key in ("ilvl", "xp_max", "honorable_kills"):
            if entry.get(key) in (0, 0.0):
                entry.pop(key)
        if not entry.get("xp_max"):
            entry.pop("xp", None)
        if entry.get("professions") in ([], {}):
            entry.pop("professions")
        for key in ("reps", "professions", "worn"):
            if isinstance(entry.get(key), dict):
                entry[key] = list(entry[key].values())
        if "worn" in entry:
            worn = _worn(entry.pop("worn"))
            if worn:
                entry["worn"] = worn
        chars[f"{name} {surname}".strip().lower()] = entry
    account = db.get("account") if isinstance(db.get("account"), dict) else {}
    return chars, account


_TSM_CHAR = re.compile(r"^s@(.+?) - (Horde|Alliance|Neutral) - (.+?)@internalData@(\w+)$")
_TSM_FACTION = re.compile(r"^f@(Horde|Alliance|Neutral) - (.+?)@internalData@(\w+)$")


def from_tsm(db: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Gold, class, professions and mail expiry from TradeSkillMaster's flat keys."""
    root = db.get("TradeSkillMasterDB") or {}
    chars: Dict[str, Dict[str, Any]] = {}
    for key, value in root.items() if isinstance(root, dict) else ():
        if not isinstance(key, str):
            continue
        m = _TSM_CHAR.match(key)
        if m:
            full, faction, realm, field = m.groups()
            name, surname = split_name(full)
            c = chars.setdefault(full.lower(), {"name": name, "surname": surname, "faction": faction.lower(),
                                                "ruleset": RULESETS.get(realm.lower(), "")})
            if field == "money" and isinstance(value, (int, float)):
                c["money"] = int(value)
            elif field == "classKey" and isinstance(value, str):
                c["class"] = value.lower()
            elif field == "playerProfessions" and isinstance(value, dict):
                c["professions"] = [{"name": pname, "skill": int(p.get("level") or 0), "max": int(p.get("maxLevel") or 0),
                                     "secondary": bool(p.get("isSecondary"))}
                                    for pname, p in value.items() if isinstance(p, dict)]
            elif field == "mailQuantity" and isinstance(value, dict):
                c["_mail_items"] = len(value)
            continue
        m = _TSM_FACTION.match(key)
        if m and m.group(3) == "expiringMail" and isinstance(value, dict):
            for full, ts in value.items():
                if isinstance(ts, (int, float)):
                    chars.setdefault(str(full).lower(), {})["_mail_expires"] = float(ts)
    for c in chars.values():
        items, expires = c.pop("_mail_items", 0), c.pop("_mail_expires", None)
        if items or expires:
            c["mail"] = {"count": 0, "unread": bool(items), "expires_at": expires}
    return {k: v for k, v in chars.items() if v.get("name")}

def read_text(text: str) -> Dict[str, Any]:
    """Every top-level assignment in a SavedVariables file. Raises ValueError on anything else."""
    return LuaReader(text).assignments()


def build_state(files: Iterable[Tuple[str, str, float]], logger=None) -> Dict[str, Any]:
    """Companion state from ``(file name, text, modified-at)`` triples, addon data over TSM's.

    Files from several account folders may be mixed; TSM files are read first
    so the addon's figures win. A file that fails to parse is skipped.
    """
    files = sorted(files, key=lambda f: (f[0] != TSM_FILE, f[0]))
    chars: Dict[str, Dict[str, Any]] = {}
    account: Dict[str, Any] = {}
    newest = 0.0
    for name, text, mtime in files:
        try:
            data = read_text(text)
        except (ValueError, RecursionError) as exc:
            if logger:
                logger.warning("Could not read %s: %s", name, exc)
            continue
        newest = max(newest, float(mtime or 0))
        if name == TSM_FILE:
            for key, c in from_tsm(data).items():
                chars.setdefault(key, {}).update(c)
            continue
        found, acct_data = from_addon(data.get("LEDForeverSyncDB") or {})
        for key, c in found.items():
            if not c.get("surname"):
                # WoW: Forever's UnitName has no surname: join the one TSM record with this first name
                same = [k for k, v in chars.items() if str(v.get("name") or "").lower() == key and v.get("surname")]
                if len(same) == 1:
                    key = same[0]
                    c = dict(c, name=chars[key]["name"], surname=chars[key]["surname"])
            chars.setdefault(key, {}).update({k: v for k, v in c.items() if v not in (None, "")})
        account.update({k: v for k, v in acct_data.items() if isinstance(v, (int, float, str))})
    return {"version": 1, "generated_at": newest,
            "account": account, "characters": sorted(chars.values(), key=lambda c: (-(c.get("level") or 0),
                                                                                    c.get("name", "")))}
