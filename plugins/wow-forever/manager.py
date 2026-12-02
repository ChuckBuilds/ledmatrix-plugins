"""WoW: Forever -- your World of Warcraft: Forever characters on an LED matrix.

Character cards (name, level, XP with rested XP, class, race, faction,
ruleset, guild, gold, mail), a rested-XP tracker that keeps filling while you
are offline, a Field of Honor PvP tracker, reputations, professions, gear,
Legacy Points, a roster leaderboard, a mailbox, and celebrations when a
character dings, ranks up, hits Exalted, gets mail or is fully rested.

Data comes from two places (see ``wowf_api`` and ``wowf_companion``): the
Battle.net profile API (a free developer client id/secret) and an optional
companion addon whose SavedVariables the desktop sync agent pushes over MQTT
or as a file. Either works alone; together they fill every screen.

Division of labour, per the project's rules: ``update()`` does every network
call and builds the content each screen shows; ``display()`` only draws, from
memory, and returns False for a screen with nothing to show so the core
rotates straight past it.
"""

import re
import time
from typing import Any, Dict, List, Optional, Tuple

from src.plugin_system.base_plugin import BasePlugin

try:
    from src.plugin_system.base_plugin import VegasDisplayMode
except ImportError:  # cores before the Vegas hooks never ask for them
    VegasDisplayMode = None

try:
    from src import __version__ as _CORE_VERSION
except ImportError:
    _CORE_VERSION = "0"
#: Core 3.8.8 redraws a Vegas pause's plugin for the whole pause.
PAUSE_REDRAWS = tuple(int(n) for n in re.findall(r"\d+", _CORE_VERSION)[:3]) >= (3, 8, 8)

import wowf_art as art
import wowf_draw as draw
import wowf_model as model
import wowf_render as render
from wowf_api import CLASS_ICON_FILES, BattleNetClient
from wowf_companion import DEFAULT_TOPIC, CompanionFeed

#: display mode -> screen key (the config name).
MODE_SCREENS = {
    "wowf_character": "character",
    "wowf_rested": "rested",
    "wowf_pvp": "pvp",
    "wowf_reputation": "reputation",
    "wowf_professions": "professions",
    "wowf_gear": "gear",
    "wowf_mail": "mail",
    "wowf_roster": "roster",
    "wowf_legacy": "legacy",
    "wowf_alerts": "alerts",
}
LIVE_MODE = "wowf_alerts"
LIST_SCREENS = ("reputation", "professions", "roster")
SCREEN_TITLES = {
    "character": ("CHARACTERS", draw.GOLD),
    "rested": ("RESTED XP", draw.ICE),
    "pvp": ("FIELD OF HONOR", draw.RED),
    "reputation": ("REPUTATION", (180, 120, 255)),
    "professions": ("PROFESSIONS", (230, 180, 90)),
    "gear": ("GEAR", draw.QUALITY_COLORS["epic"]),
    "mail": ("MAILBOX", draw.GOLD_HI),
    "roster": ("ROSTER", draw.GOLD),
    "legacy": ("LEGACY", draw.LEGACY),
    "alerts": ("HUZZAH!", draw.GOLD),
}
SCREEN_KEYS = tuple(k for k in MODE_SCREENS.values() if k != "alerts")
SCREEN_ON_BY_DEFAULT = {key: True for key in SCREEN_KEYS}
SCREEN_ON_BY_DEFAULT.update({"professions": False, "legacy": False})
ROSTER_SORT_LABELS = {"level": "BY LEVEL", "item_level": "BY ITEM LVL", "gold": "BY GOLD",
                      "honor": "BY RANK", "rested": "BY RESTED"}
ITEM_SECONDS_DEFAULT = 7
PAGE_SECONDS = 8
ALERT_SECONDS = 8
FIXED_ITEMS_PER_SCREEN = 3
#: How long each screen's intro runs before its frame stops moving.
_INTRO_SECONDS = {
    "character": 2.2, "rested": 2.2, "pvp": 1.8, "reputation": 2.0, "professions": 2.0,
    "gear": 1.4, "mail": 2.0, "roster": 2.0, "legacy": 1.4, "alerts": 0.0,
}
ALERT_KINDS = ("level_up", "rank_up", "exalted", "mail", "rested_full")


class WowForeverPlugin(BasePlugin):
    """World of Warcraft: Forever characters, animated."""

    def __init__(self, plugin_id: str, config: Dict[str, Any], display_manager,
                 cache_manager, plugin_manager):
        """Read the config, then set up the Battle.net client and the companion feed.

        Nothing is fetched here: the first :meth:`update` does that. The companion
        feed starts its receiver (or MQTT client) straight away so the pairing card
        can show on the first frame.
        """
        super().__init__(plugin_id, config, display_manager, cache_manager, plugin_manager)
        self._load_config(config)
        self.api = BattleNetClient(cache_manager, self.logger, plugin_id, self.client_id, self.client_secret,
                                   self.region, self.request_timeout)
        self.companion = CompanionFeed(cache_manager, self.logger, plugin_id)
        self._apply_companion()

        self.modes = list(MODE_SCREENS)
        self.current_mode_index = 0
        self.characters: List[Dict[str, Any]] = []
        self.account: Dict[str, Any] = {}
        self.content: Dict[str, List[Dict[str, Any]]] = {}
        self.last_update = 0.0
        self.data_version = 0
        self.problem: Optional[str] = None

        self.alerts = model.AlertQueue(min_gap=15.0)
        self._snapshot: Optional[Dict[str, Dict[str, Any]]] = None
        self._restore_snapshot()

        self._current_mode: Optional[str] = None
        self._current_screen: Optional[str] = None
        self._mode_started = 0.0
        self._last_frame_at = 0.0
        self._frame_cache: Dict[Tuple[Any, ...], Any] = {}
        self._shown_key: Optional[Tuple[Any, ...]] = None
        self._last_warning = 0.0
        self._pause_turn = -1
        self._pause_first = 0
        self._pause_start = 0.0
        self._pause_steps: List[float] = []
        self._pause_drawn: Optional[int] = None
        self._pause_seconds = float(self.item_seconds)
        self._in_pause = False

        self.logger.info("WoW: Forever initialised: %sx%s panel, %d listed character(s), companion %s, API %s",
                         self.display_manager.width, self.display_manager.height, len(self.manual),
                         self.transport, "on" if self.api.configured else "off (no client id/secret)")

    # ------------------------------------------------------------------
    # configuration

    def _apply_companion(self) -> None:
        """Hand the companion settings to the feed (starts or stops the receiver / MQTT as needed)."""
        self.companion.receiver.keep_code_visible = self.show_pairing_code
        self.companion.configure(self.transport, self.companion_settings)
    # ------------------------------------------------------------------

    def _load_config(self, config: Dict[str, Any]) -> None:
        """Read every setting into attributes, with defaults and bounds.

        Each schema key has exactly one ``config.get(key, default)`` here (a repo
        check enforces it), so this is the place to see what a setting does.
        """
        self.region = str(config.get("region", "us") or "us").lower()
        bnet = config.get("battlenet") or {}
        self.client_id = str(bnet.get("client_id", "") or "").strip()
        self.client_secret = str(bnet.get("client_secret", "") or "").strip()

        self.manual: List[Dict[str, Any]] = []
        for entry in config.get("characters") or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "") or "").strip()
            surname = str(entry.get("surname", "") or "").strip()
            if name and not surname and " " in name:
                name, surname = model.split_full_name(name)
            if not name:
                continue
            self.manual.append({"name": name, "surname": surname,
                                "nickname": str(entry.get("nickname", "") or "").strip(),
                                "enabled": bool(entry.get("enabled", True))})
        self.auto_discover = bool(config.get("auto_discover", True))
        self.min_level = _safe_int(config.get("min_level", 1), 1, 1, model.MAX_LEVEL)

        fields_cfg = config.get("fields") or {}
        self.fields = {key: bool(fields_cfg.get(key, default)) for key, default in render.DEFAULT_FIELDS.items()}

        screens = config.get("screens") or {}
        self.screens: Dict[str, Dict[str, Any]] = {}
        for key in SCREEN_KEYS:
            entry = screens.get(key) or {}
            self.screens[key] = {
                "enabled": bool(entry.get("enabled", SCREEN_ON_BY_DEFAULT[key])),
                "duration": _safe_int(entry.get("duration", 0), 0, 0, 300),
            }
        roster_cfg = screens.get("roster") or {}
        self.roster_sort = str(roster_cfg.get("sort_by", "level") or "level")
        if self.roster_sort not in model.ROSTER_SORTS:
            self.roster_sort = "level"
        rep_cfg = screens.get("reputation") or {}
        self.rep_watchlist = [str(n) for n in (rep_cfg.get("watchlist") or []) if str(n).strip()][:12]
        self.rep_use_watched = bool(rep_cfg.get("use_watched", True))
        self.rep_rows = _safe_int(rep_cfg.get("max_rows", 6), 6, 1, 12)
        mail_cfg = screens.get("mail") or {}
        self.mail_when_empty = bool(mail_cfg.get("show_when_empty", False))
        pvp_cfg = screens.get("pvp") or {}
        self.season_start = str(pvp_cfg.get("season_start", "") or "").strip()
        self.season_weeks = _safe_int(pvp_cfg.get("season_weeks", model.SEASON_WEEKS), model.SEASON_WEEKS, 1, 26)
        self.weekly_rank_cap = _safe_int(pvp_cfg.get("weekly_rank_point_cap", 0), 0, 0, 1000000)

        alerts = config.get("alerts") or {}
        self.alerts_enabled = bool(alerts.get("enabled", True))
        self.live_priority = bool(alerts.get("live_priority", True))
        self.alert_kinds = {kind: bool(alerts.get(kind, True)) for kind in ALERT_KINDS}
        self.alert_seconds = _safe_int(alerts.get("duration", ALERT_SECONDS), ALERT_SECONDS, 3, 60)

        rested_cfg = config.get("rested") or {}
        self.well_rested = _safe_int(rested_cfg.get("well_rested_rank", 0), 0, 0, 5)

        comp = config.get("companion") or {}
        self.transport = str(comp.get("transport", "app") or "off")
        self.companion_settings = {
            "mqtt_host": str(comp.get("mqtt_host", "") or "").strip(),
            "mqtt_port": _safe_int(comp.get("mqtt_port", 1883), 1883, 1, 65535),
            "mqtt_username": str(comp.get("mqtt_username", "") or ""),
            "mqtt_password": str(comp.get("mqtt_password", "") or ""),
            "mqtt_topic": str(comp.get("mqtt_topic", DEFAULT_TOPIC) or DEFAULT_TOPIC),
            "mqtt_tls": bool(comp.get("mqtt_tls", False)),
            "file_path": str(comp.get("file_path", "") or "").strip(),
            "listen_port": _safe_int(comp.get("listen_port", 5771), 5771, 1024, 65535),
        }
        self.show_pairing_code = bool(comp.get("show_pairing_code", False))
        self.stale_hours = _safe_int(comp.get("stale_hours", 48), 48, 1, 24 * 30)

        self.display_duration = _safe_int(config.get("display_duration", 20), 20, 5, 300)
        self.api_refresh = _safe_int(config.get("update_interval", 900), 900, 300, 86400)
        self.item_seconds = _safe_int(config.get("item_seconds", ITEM_SECONDS_DEFAULT), ITEM_SECONDS_DEFAULT, 3, 60)
        adv = config.get("advanced") or {}
        self.animations = bool(adv.get("animations", True))
        self.animation_fps = _safe_int(adv.get("animation_fps", 30), 30, 5, 60)
        self.request_timeout = _safe_int(adv.get("request_timeout", 15), 15, 5, 60)
        self.vegas_label = str(adv.get("vegas_label", "MY HEROES") or "MY HEROES")[:16]
        self.official_icons = bool(adv.get("official_icons", True))
        if not self.official_icons:
            art.clear_official()
        self.vegas_mode = config.get("vegas_mode")

    def on_config_change(self, new_config: Dict[str, Any]) -> None:
        """Apply new settings from the web UI without a restart, then refresh."""
        super().on_config_change(new_config)
        self.config = new_config
        self._load_config(new_config)
        self.api.client_id, self.api.client_secret = self.client_id, self.client_secret
        self.api.region = self.region if self.region in ("us", "eu", "kr", "tw") else "us"
        self.api.timeout = float(self.request_timeout)
        self.api._token = None
        self._apply_companion()
        self._frame_cache.clear()
        self._shown_key = None
        self.update()

    # ------------------------------------------------------------------
    # update: the only place with network calls
    # ------------------------------------------------------------------

    def get_update_interval(self) -> Optional[float]:
        """Every minute (15 s for the app, so a /reload shows quickly): cheap while nothing is
        stale, as the API is cached for update_interval."""
        return 15.0 if self.transport == "app" else 60.0

    def update(self) -> None:
        """Called by LEDMatrix on the update interval: fetch, merge and rebuild the screens.

        Never raises: one bad payload or API hiccup is logged and the screens keep
        the last good data.
        """
        try:
            self._refresh(time.time())
        except Exception as exc:  # noqa: BLE001 - a bad payload must not take the loop down
            self.logger.error("WoW: Forever update failed: %s", exc, exc_info=True)

    def _refresh(self, now: float) -> None:
        """Gather characters from the companion feed and the API, merge them, and rebuild content.

        Order: companion state first (newest addon data), then the listed
        characters plus, with ``auto_discover``, every character the addon saw.
        Each is merged with its API profile (if keys are set), icons are loaded,
        level-ups and the like are detected, and the per-screen content is rebuilt.
        """
        self.companion.poll()
        comp_state = self.companion.state() or {}
        comp_chars: Dict[str, Dict[str, Any]] = comp_state.get("characters") or {}
        comp_at = comp_state.get("generated_at")
        self.account = dict(comp_state.get("account") or {})

        comp_chars = self._adopt_surnames(comp_chars)
        wanted: List[Dict[str, Any]] = [m for m in self.manual if m["enabled"]]
        hidden = {model.char_key(m["name"], m["surname"]) for m in self.manual if not m["enabled"]}
        listed = {model.char_key(m["name"], m["surname"]) for m in wanted}
        if self.auto_discover:
            for key, fields in sorted(comp_chars.items(), key=lambda kv: -(kv[1].get("level") or 0)):
                if key not in listed and key not in hidden:
                    wanted.append({"name": fields.get("name"), "surname": fields.get("surname"), "nickname": ""})
                    listed.add(key)

        chars: List[Dict[str, Any]] = []
        problems = []
        static_ns = f"static-classic1x-{self.api.region}"
        for entry in wanted:
            key = model.char_key(entry["name"], entry["surname"])
            api_part, api_at = {}, None
            if self.api.configured or self.api.read(self.api.key("char", key, "summary")):
                raw = self.api.character(entry["name"], entry["surname"], self.api_refresh)
                api_part = model.normalize_api(raw.get("summary"), raw.get("equipment"), raw.get("reputations"),
                                               raw.get("professions"), raw.get("pvp-summary"))
                api_at = raw.get("fetched_at")
                if raw.get("summary"):
                    static_ns = self.api.static_namespace(raw.get("summary"))
            comp_part = comp_chars.get(key)
            if not api_part and not comp_part:
                problems.append(f"{entry['name']} {entry['surname']}".strip())
                continue
            char = model.merge(api_part, comp_part, entry, api_at, comp_at)
            if (char.get("level") or model.MAX_LEVEL) < self.min_level:
                continue
            chars.append(char)
        self.characters = chars
        if self._load_icons(chars, static_ns):
            self.data_version += 1
        self.problem = None
        if not chars:
            if not self.api.configured and self.transport == "off" and not comp_chars:
                self.problem = "Install the LEDForeverSync app on your PC, or add Battle.net keys"
            elif problems:
                self.problem = f"No data yet for {', '.join(problems[:3])}"
            self._warn_occasionally(f"WoW: Forever has nothing to show: {self.problem or 'no characters'}")

        self._detect(now)
        self._build_content(now)
        self.last_update = now
        self.data_version += 1
        self._frame_cache.clear()

    # alerts ------------------------------------------------------------

    def _load_icons(self, chars: List[Dict[str, Any]], namespace: str) -> bool:
        """Download (or read from cache) Blizzard's class icons and the icons of the most worn items.

        Class icons and items the addon reported come straight from Blizzard's public icon server by
        file number, so they work without Battle.net keys; other items need the API's media lookup.
        """
        if not self.official_icons:
            return False
        new = False
        id_by_class = {v: k for k, v in model.CLASS_IDS.items()}
        for c in chars:
            cls = str(c.get("class") or "").lower()
            if cls and not art.has_official("class", cls):
                data = self.api.file_icon(CLASS_ICON_FILES.get(cls))
                cid = c.get("class_id") or id_by_class.get(cls)
                if data is None and cid and self.api.configured:
                    data = self.api.icon("playable-class", cid, namespace)
                new |= art.set_official("class", cls, data)
            for wi in (c.get("worn") or [])[:4]:
                iid = wi.get("item_id")
                if not iid or art.has_official("item", iid):
                    continue
                data = self.api.file_icon(wi.get("icon")) if wi.get("icon") else None
                if data is None and self.api.configured:
                    data = self.api.icon("item", iid, namespace)
                new |= art.set_official("item", iid, data)
        return new

    def _adopt_surnames(self, comp_chars: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """Give a surname-less companion record the surname of the one listed character with that first name.

        The game's ``UnitName`` returns only the first name on WoW: Forever, so the addon may not know the
        surname; the Battle.net API and the Characters list do.
        """
        out = dict(comp_chars)
        for key, fields in comp_chars.items():
            if fields.get("surname") or not fields.get("name"):
                continue
            first = str(fields["name"]).lower()
            matches = [m for m in self.manual if m.get("surname") and str(m.get("name") or "").lower() == first]
            if len(matches) != 1:
                continue
            target = model.char_key(matches[0]["name"], matches[0]["surname"])
            if target in out:
                continue
            out[target] = dict(fields, name=matches[0]["name"], surname=matches[0]["surname"])
            out.pop(key, None)
        return out

    def _snapshot_key(self) -> str:
        """Cache key for the last-seen snapshot (used to detect level-ups across restarts)."""
        return f"{self.plugin_id}:snapshot"

    def _restore_snapshot(self) -> None:
        """Load the last snapshot and any queued celebrations, so a restart neither repeats nor loses one."""
        entry = self.api.read(self._snapshot_key())
        data = (entry or {}).get("data") or {}
        if isinstance(data, dict) and isinstance(data.get("snapshot"), dict):
            self._snapshot = data["snapshot"]
            self.alerts.add(data.get("pending") or [])
            self.alerts.seen_keys = list(data.get("seen") or [])[-200:]

    def _detect(self, now: float) -> None:
        """Compare this update with the last snapshot and queue celebrations (DING!, rank up...).

        On the very first update there is no snapshot, so nothing fires: data
        loading for the first time is not an achievement.
        """
        if not self.characters:
            return
        snap = model.snapshot(self.characters, now, self.well_rested)
        if self.alerts_enabled:
            before = None if self._snapshot is None else {k: v for k, v in self._snapshot.items() if k in snap}
            events = model.detect_events(before, snap, now, self.alert_kinds)
            added = self.alerts.add(events)
            if added:
                self.logger.info("Celebrations queued: %s", ", ".join(e["key"] for e in events[:added]))
        merged = dict(self._snapshot or {})
        merged.update(snap)
        self._snapshot = merged
        self.api.write(self._snapshot_key(), {"snapshot": merged, "pending": self.alerts.pending,
                                              "seen": self.alerts.seen_keys[-200:]}, now)

    # ------------------------------------------------------------------
    # content: what each screen shows, built once per update
    # ------------------------------------------------------------------

    def _wide(self) -> bool:
        """The panel is wide enough (192+ px at base size) for the side-by-side layouts."""
        _, bw, _ = render.base_size(self.display_manager.width, self.display_manager.height)
        return bw >= 192

    def _paired(self, chars: List[Dict[str, Any]], extra: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """One item per character, or two per item on a wide panel."""
        extra = extra or {}
        if not self._wide():
            return [dict(extra, char=c) for c in chars]
        items = []
        for i in range(0, len(chars), 2):
            item = dict(extra, char=chars[i])
            if i + 1 < len(chars):
                item["pair"] = dict(extra, char=chars[i + 1])
            items.append(item)
        return items

    def _build_content(self, now: float) -> None:
        """Per-screen item lists from the merged characters, honouring the field and screen toggles.

        A screen with nothing to show gets no entry, so the rotation skips it.
        """
        chars = self.characters
        f = self.fields
        content: Dict[str, List[Dict[str, Any]]] = {}
        if chars:
            content["character"] = [{"char": c} for c in chars]

        if f["rested"] and f["xp"]:
            rested = [c for c in chars if model.rested_now(c, now, self.well_rested)]
            if rested:
                content["rested"] = self._paired(rested)

        if f["honor"] or f["pvp_rank"]:
            season = model.season_progress(self.season_start, now, self.season_weeks)
            pvp = [c for c in chars if (f["honor"] and (c.get("honor") is not None or c.get("honorable_kills")
                                                        or c.get("bg_played")))
                   or (f["pvp_rank"] and c.get("rank"))]
            if pvp:
                content["pvp"] = self._paired(pvp, {"season": season, "rp_cap": self.weekly_rank_cap or None})

        if f["reputation"]:
            items = []
            for c in chars:
                reps = model.rep_list(c, self.rep_watchlist, self.rep_rows, self.rep_use_watched)
                if reps:
                    bright, dark = draw.faction_colors(c.get("faction"))
                    items.append({"title": model.full_name(c), "right": "REP", "rows": reps, "char": c,
                                  "colors": (draw.scale(bright, 0.55), draw.scale(dark, 0.9))})
            if items:
                content["reputation"] = items

        if f["professions"]:
            items = []
            for c in chars:
                profs = sorted(c.get("professions") or [], key=lambda p: (p.get("secondary", False), -p.get("skill", 0)))
                if profs:
                    items.append({"title": model.full_name(c), "right": "SKILLS", "rows": profs, "char": c,
                                  "colors": ((120, 80, 30), (60, 36, 12))})
            if items:
                content["professions"] = items

        gear = [c for c in chars if (f["item_level"] and c.get("ilvl")) or c.get("gear_quality") or c.get("worn")
                or (f["durability"] and c.get("durability") is not None)]
        if gear:
            content["gear"] = self._paired(gear)

        if f["mail"]:
            rows = []
            for c in chars:
                info = model.mail_info(c, now)
                if info:
                    rows.append(dict(info, char=c))
            rows.sort(key=lambda r: (r["expires_in"] if r.get("expires_in") is not None else 9e12))
            if rows or (self.mail_when_empty and chars):
                content["mail"] = [{"rows": rows}]

        if len(chars) >= 2:
            ordered = model.sort_roster(chars, self.roster_sort, now, self.well_rested)
            rows = [self._roster_row(c, i, now) for i, c in enumerate(ordered)]
            content["roster"] = [{"title": "ROSTER", "right": ROSTER_SORT_LABELS.get(self.roster_sort, ""),
                                  "rows": rows, "colors": ((140, 96, 10), (70, 30, 90))}]

        if f["legacy"]:
            earned = model._int(self.account.get("legacy_points"))
            rows = [{"char": c, "spent": c["legacy_spent"]} for c in chars if c.get("legacy_spent") is not None]
            if earned is not None or rows:
                content["legacy"] = [{"earned": earned, "rows": rows}]
        self.content = content

    def _roster_row(self, c: Dict[str, Any], rank: int, now: float) -> Dict[str, Any]:
        """One roster line for ``c``: the value shown depends on the chosen sort."""
        by = self.roster_sort
        if by == "gold" and self.fields["gold"] and c.get("money") is not None:
            value, color = model.fmt_gold(c["money"], True), draw.GOLD
        elif by == "honor" and c.get("rank"):
            value, color = model.rank_name(c["rank"], c.get("faction"), True), draw.SILVER
        elif by == "honor" and c.get("honor") is not None:
            value, color = model.fmt_thousands(c["honor"]), draw.WHITE
        elif by == "item_level" and c.get("ilvl"):
            value, color = f"IL{c['ilvl']}", draw.mix(draw.QUALITY_COLORS["epic"], draw.WHITE, 0.3)
        elif by == "rested":
            r = model.rested_now(c, now, self.well_rested)
            value, color = (f"{int(round(r['frac'] * 100))}%" if r else "MAX"), draw.ICE
        else:
            value, color = f"LV{c.get('level') or '?'}", draw.GOLD
        return {"char": c, "rank": rank, "value": value, "value_color": color}

    # ------------------------------------------------------------------
    # display
    # ------------------------------------------------------------------

    def _status(self, now: float) -> Tuple[str, Any]:
        """The status band text ("SYNCED 5M AGO") and colour; orange once data is older than ``stale_hours``."""
        comp = self.companion.state() or {}
        stamps = [s for s in (comp.get("generated_at"),) if s]
        for c in self.characters:
            api_at = (c.get("sources") or {}).get("api")
            if api_at:
                stamps.append(api_at)
        if not stamps:
            return "", draw.GRAY
        age = now - max(stamps)
        color = draw.ORANGE if age > self.stale_hours * 3600 else draw.GRAY
        return f"SYNCED {model.fmt_ago(age)}", color

    def _ctx(self, now: Optional[float] = None, right: str = "") -> render.RenderContext:
        """The render context: time, animation on/off, field toggles and the status band."""
        now = time.time() if now is None else now
        status, color = self._status(now)
        return render.RenderContext(now=now, animate=self.animations, fields=self.fields,
                                    well_rested=self.well_rested, status=status, status_color=color, right=right)

    @property
    def needs_high_fps(self) -> bool:
        """High FPS only with animation on, while one of this plugin's screens is up."""
        return bool(self.animations and self._current_screen is not None)

    def _on(self, screen: str) -> bool:
        """Whether ``screen`` is enabled. The pairing card can borrow the character screen when the app asks."""
        if screen == "alerts":
            return self.alerts_enabled
        if screen == "character" and self._code_requested():
            return True  # the pairing card shows even with the character screen off
        return self.screens.get(screen, {}).get("enabled", False)

    def display(self, force_clear: bool = False, display_mode: Optional[str] = None) -> bool:
        """Draw the current screen. Returns False when there is nothing to show (LEDMatrix moves on).

        Within a screen, items (one per character, or pages of a list) advance
        every ``item_seconds``; frames are cached so a still screen costs nothing.
        """
        if display_mode is None and self.enabled and self._vegas_pauses():
            return self._display_pause(time.time(), force_clear)
        self._in_pause = False
        mode = display_mode or self.modes[self.current_mode_index % len(self.modes)]
        screen = MODE_SCREENS.get(mode)
        if screen is None or not self.enabled:
            return False
        now = time.time()
        entering = mode != self._current_mode or force_clear
        if entering:
            if self._current_screen == "alerts" and screen != "alerts":
                self.alerts.finish()
            self._current_mode = mode
            self._mode_started = now
            self._last_frame_at = 0.0
            self._shown_key = None
        self._current_screen = screen
        if not self._on(screen):
            return False
        if screen == "alerts":
            return self._display_alert(now, force_clear)
        items = self._screen_items(screen)
        if not items:
            return False
        elapsed = now - self._mode_started
        per = PAGE_SECONDS if screen in LIST_SCREENS else self.item_seconds
        index = int(elapsed // per) % len(items)
        t = elapsed - int(elapsed // per) * per
        return self._show(screen, index, items[index], t, now, force_clear)

    def _pairing_item(self) -> Optional[Dict[str, Any]]:
        """The pair-your-PC card while the app transport waits for (another) PC."""
        receiver = self.companion.receiver
        if self.transport != "app" or not (receiver.running or receiver.error):
            return None
        if not receiver.pairing_open():  # the same rule decides whether a typed code is accepted
            return None
        return {"pairing": receiver.pairing_info()}

    def _code_requested(self) -> bool:
        """The app is waiting for the code: the pairing card takes the panel."""
        return self.transport == "app" and self.companion.receiver.code_requested()

    def _screen_items(self, screen: str) -> List[Dict[str, Any]]:
        """Items for ``screen``. On the character screen the pairing card comes first, or alone
        while the app is waiting for the code.
        """
        if screen == "character":
            card = self._pairing_item()
            if card and self._code_requested():
                return [card]  # nothing else while someone is reading the code
            if card:
                return [card] + list(self.content.get(screen) or [])
        items = self.content.get(screen) or []
        return self._pages(screen, items) if screen in LIST_SCREENS else items

    def _pages(self, screen: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Split list screens (mail, roster) into pages that fit the panel; at most two pages."""
        _, bw, bh = render.base_size(self.display_manager.width, self.display_manager.height)
        capacity = max(1, render.list_capacity(bw, bh))
        pages = []
        for item in items:
            rows = item.get("rows") or []
            for start in range(0, min(len(rows), capacity * 2), capacity):
                pages.append(dict(item, rows=rows[start:start + capacity]))
        return pages

    def _renderer_for(self, screen: str):
        """The render function for a screen."""
        return {
            "character": render.character, "rested": render.rested, "pvp": render.pvp,
            "reputation": render.reputation, "professions": render.professions, "gear": render.gear,
            "mail": render.mail, "roster": render.roster, "legacy": render.legacy, "alerts": render.alert,
        }[screen]

    def _show(self, screen: str, index: int, item: Dict[str, Any], t: float, now: float,
              force_clear: bool) -> bool:
        """Render (or reuse) one frame and push it to the panel.

        The cache key includes the data version, the receiver version (pairing card
        changes) and the current minute (rested XP and "synced ago" move with the
        clock). While animating, frames are throttled to ``animation_fps``.
        """
        w, h = self.display_manager.width, self.display_manager.height
        # The minute is in the key: rested XP and "synced ... ago" move with the clock.
        key = (screen, index, self.data_version, self.companion.receiver.version, w, h, int(now // 60))
        if not force_clear and key in self._frame_cache:
            if self._shown_key == key:
                return True
            frame = self._frame_cache[key]
        else:
            if self.animations and not force_clear and now - self._last_frame_at < 1.0 / self.animation_fps:
                return True
            title, color = SCREEN_TITLES.get(screen, ("FOREVER", draw.GOLD))
            ctx = self._ctx(now)
            try:
                frame = render.render_frame(self._renderer_for(screen), ctx, item, w, h,
                                            t if self.animations else 99.0, title, color)
            except Exception as exc:  # noqa: BLE001 - never lose the loop to a draw
                self.logger.error("Could not draw %s: %s", screen, exc, exc_info=True)
                return False
            still = (not self.animations) or t >= _INTRO_SECONDS.get(screen, 0.0)
            if still and not ctx.moving and screen != "alerts":
                self._frame_cache[key] = frame
                while len(self._frame_cache) > 64:
                    self._frame_cache.pop(next(iter(self._frame_cache)))
        self._last_frame_at = now
        self.display_manager.image.paste(frame, (0, 0))
        self.display_manager.update_display()
        self._shown_key = key if key in self._frame_cache else None
        return True

    def _display_alert(self, now: float, force_clear: bool) -> bool:
        """Show the current celebration, or the next queued one; False when none is due."""
        current = self.alerts.current
        if current is not None and now - current.get("shown_at", now) >= self.alert_seconds:
            self.alerts.finish()
            return False
        alert = self.alerts.take(now)
        if alert is None:
            return False
        char = next((c for c in self.characters if c["key"] == alert.get("char")), None)
        if char is None:
            self.alerts.finish()
            return False
        item = dict(alert, char=char)
        t = now - alert.get("shown_at", now)
        return self._show("alerts", 0, item, t, now, force_clear)

    # ------------------------------------------------------------------
    # duration and live priority
    # ------------------------------------------------------------------

    def get_display_duration(self) -> float:
        """How long LEDMatrix should stay on this mode: the screen's own duration, or
        long enough to show every character (or page) once.
        """
        if self._in_pause:
            return self._pause_seconds
        screen = self._current_screen
        if screen is None:
            return float(self.display_duration)
        if screen == "alerts":
            return float(self.alert_seconds)
        configured = self.screens.get(screen, {}).get("duration", 0)
        if configured:
            return float(configured)
        if screen in LIST_SCREENS:
            count, per = len(self._pages(screen, self.content.get(screen) or [])), PAGE_SECONDS
        else:
            count, per = len(self.content.get(screen) or []), self.item_seconds
        if not count:
            return float(self.display_duration)
        return float(max(per, min(90, count * per)))

    def has_live_priority(self) -> bool:
        """Ask LEDMatrix to interrupt the rotation: for celebrations (if enabled) and while the app
        waits for the pairing code.
        """
        return bool(self.alerts_enabled and self.live_priority) or self._code_requested()

    def has_live_content(self) -> bool:
        """A celebration is waiting, or the app wants the pairing code shown. Attribute reads only."""
        if self._code_requested():
            return True
        if not (self.alerts_enabled and self.live_priority) or not self.characters:
            return False
        return self.alerts.can_show(time.time())

    def get_live_modes(self) -> List[str]:
        """Which mode to jump to when interrupting: the pairing card, or the alerts."""
        return ["wowf_character"] if self._code_requested() else [LIVE_MODE]

    # ------------------------------------------------------------------
    # Vegas
    # ------------------------------------------------------------------

    def get_vegas_content(self) -> Optional[List[Any]]:
        """Images for the Vegas ticker: a title card plus one compact card per character
        (or still frames of every screen in ``fixed`` mode).
        """
        if self.vegas_mode == "fixed":
            blocks = self._panel_blocks()
            if blocks:
                return blocks
        if not self.characters:
            return None
        height = self.display_manager.height
        ctx = self._ctx()
        cards = [render.vegas_title(height, self.vegas_label)]
        for c in self.characters:
            try:
                cards.append(render.vegas_entry(ctx, c, height))
            except Exception as exc:  # noqa: BLE001 - one bad card must not blank the ticker
                self.logger.error("Could not draw the ticker card for %s: %s", c.get("key"), exc, exc_info=True)
        return cards

    def _playlist(self) -> List[Tuple[str, List[Dict[str, Any]]]]:
        """Every enabled screen with content, in rotation order."""
        playlist = []
        for screen in SCREEN_KEYS:
            if not self._on(screen):
                continue
            items = self._screen_items(screen)
            if items:
                playlist.append((screen, items))
        return playlist

    def _still_frame(self, screen: str, item: Dict[str, Any], w: int, h: int) -> Any:
        """The final (non-animated) frame of one item, for the ticker."""
        title, color = SCREEN_TITLES.get(screen, ("FOREVER", draw.GOLD))
        ctx = self._ctx()
        ctx.animate = False
        return render.render_frame(self._renderer_for(screen), ctx, item, w, h, 99.0, title, color)

    def _panel_blocks(self) -> List[Any]:
        """Still frames of every screen, a few items each, for ``fixed`` Vegas mode."""
        w, h = self.display_manager.width, self.display_manager.height
        blocks: List[Any] = []
        for screen, items in self._playlist():
            for item in items[:FIXED_ITEMS_PER_SCREEN]:
                try:
                    blocks.append(self._still_frame(screen, item, w, h))
                except Exception as exc:  # noqa: BLE001
                    self.logger.error("Could not draw %s for Vegas: %s", screen, exc, exc_info=True)
        return blocks

    def _vegas_pauses(self) -> bool:
        """Whether Vegas mode pauses on this plugin (static) instead of scrolling it."""
        getter = getattr(self, "get_vegas_participation", None)
        if getter is not None:
            try:
                return getter() == "pause"
            except Exception as exc:  # noqa: BLE001
                self.logger.debug("get_vegas_participation() failed: %s", exc)
        return self.vegas_mode == "static"

    def _display_pause(self, now: float, force_clear: bool) -> bool:
        """A Vegas pause: walk the playlist on a timer, one screen per step."""
        self._in_pause = True
        self._current_mode = None
        self._current_screen = None
        self._shown_key = None
        playlist = self._playlist()
        if not playlist:
            self._pause_seconds = 1.0
            return False
        n = len(playlist)
        if force_clear or self._pause_turn < 0 or now - self._pause_start >= self._pause_seconds:
            self._pause_first = self._pause_turn + 1
            self._pause_start = now
            self._pause_drawn = None
            self._pause_steps = [
                float(PAGE_SECONDS if playlist[(self._pause_first + i) % n][0] in LIST_SCREENS else self.item_seconds)
                for i in range(n if PAUSE_REDRAWS else 1)]
            self._pause_seconds = sum(self._pause_steps)
        step, ends = 0, self._pause_steps[0]
        while step + 1 < len(self._pause_steps) and now - self._pause_start >= ends:
            step += 1
            ends += self._pause_steps[step]
        self._pause_turn = self._pause_first + step
        if self._pause_turn == self._pause_drawn:
            return True
        screen, items = playlist[self._pause_turn % n]
        item = items[(self._pause_turn // n) % len(items)]
        w, h = self.display_manager.width, self.display_manager.height
        try:
            frame = self._still_frame(screen, item, w, h)
        except Exception as exc:  # noqa: BLE001
            self.logger.error("Could not draw %s: %s", screen, exc, exc_info=True)
            return False
        self.display_manager.image.paste(frame, (0, 0))
        self.display_manager.update_display()
        self._pause_drawn = self._pause_turn
        return True

    def get_vegas_content_type(self) -> str:
        """The ticker shows several cards from this plugin."""
        return "multi"

    def get_vegas_display_mode(self):
        """The configured Vegas mode as LEDMatrix's enum (scroll if the core predates it)."""
        if VegasDisplayMode is None:
            return "scroll"
        if self.vegas_mode:
            try:
                return VegasDisplayMode(self.vegas_mode)
            except ValueError:
                self.logger.warning("Invalid vegas_mode '%s', using scroll", self.vegas_mode)
        return VegasDisplayMode.SCROLL

    # ------------------------------------------------------------------
    # housekeeping
    # ------------------------------------------------------------------

    def _warn_occasionally(self, message: str) -> None:
        """Log a warning at most every ten minutes (a missing character shouldn't flood the log)."""
        now = time.time()
        if now - self._last_warning >= 600:
            self._last_warning = now
            self.logger.warning(message)

    def get_info(self) -> Dict[str, Any]:
        """Status for the LEDMatrix web UI and API: characters, sources, pairing, problems."""
        info = super().get_info()
        comp = self.companion.state() or {}
        info.update({
            "characters": [c["key"] for c in self.characters],
            "screens_with_content": sorted(self.content),
            "api_configured": self.api.configured,
            "api_last_error": self.api.last_error,
            "companion_transport": self.transport,
            "companion_connected": self.companion.connected,
            "app_paired_devices": [d.get("name") for d in self.companion.receiver.devices],
            "app_last_sync": self.companion.receiver.last_sync,
            "companion_generated_at": comp.get("generated_at"),
            "pending_alerts": len(self.alerts.pending),
            "problem": self.problem,
            "last_update": self.last_update,
        })
        return info

    def cleanup(self) -> None:
        """Stop the receiver / MQTT client and close the HTTP session when the plugin unloads."""
        self._frame_cache.clear()
        self.companion.stop()
        self.api.close()
        super().cleanup()


def _safe_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    """``value`` as an int clamped to ``[minimum, maximum]``; ``default`` if it isn't a number."""
    try:
        return max(minimum, min(maximum, int(value)))
    except (TypeError, ValueError):
        return default
