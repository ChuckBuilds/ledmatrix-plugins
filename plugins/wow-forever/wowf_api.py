"""Battle.net profile API for WoW: Forever, and the cache around it.

Blizzard has not documented a Forever API. What players have mapped by
probing (Blizzard API forum, November 2026), and what this client relies on:

* OAuth client credentials: ``POST https://oauth.battle.net/token`` with the
  client id and secret from develop.battle.net (Basic auth). No user login.
* Host ``https://{region}.api.blizzard.com``; namespaces
  ``profile-forever-{region}`` and ``dynamic-forever-{region}``.
* Forever has no realms: a character is ``/profile/wow/character/{name}-{surname}``,
  lowercase. Characters appear from level 10, after a logout, and the data
  can lag by several minutes.
* A 403 means the namespace was not recognised; a 404 means no data (the
  character is unknown, or that sub-resource does not exist for Forever).

Caching follows Fantasy Blitz: each value is stored as ``{"fetched_at",
"data"}`` and read back without expiry, so the plugin judges freshness itself
and falls back to the last good copy when a fetch fails. A sub-resource that
answers 404 is remembered as missing for a day, so a Forever gap (no PvP
summary, say) costs one request a day rather than one per update.
"""

import base64
import logging
import re
import time
from typing import Any, Callable, Dict, Optional
from urllib.parse import quote

import requests

USER_AGENT = "LEDMatrix-WoWForever/1.0 (+https://github.com/ChuckBuilds/ledmatrix-plugins)"
TOKEN_URL = "https://oauth.battle.net/token"  # nosec B105 - an endpoint URL, not a password
API_HOST = "https://{region}.api.blizzard.com"
REGIONS = ("us", "eu", "kr", "tw")
#: The character sub-resources fetched, and how long each stays fresh.
SUBRESOURCES = {
    "equipment": 3600,
    "reputations": 3600,
    "professions": 6 * 3600,
    "pvp-summary": 1800,
}
MISSING_TTL = 86400
#: Official icons change only with a game patch.
ICON_TTL = 30 * 86400
ICON_MAX_BYTES = 256 * 1024
#: Blizzard's public icon server. WoW: Forever icons are named by the game's icon
#: file number, so they need no API key: only the number, which the addon reports.
RENDER_HOST = "https://render.worldofwarcraft.com/"
#: Forever's class icon file numbers (from the Game Data API's playable-class media).
CLASS_ICON_FILES = {"warrior": 626008, "paladin": 626003, "hunter": 626000, "rogue": 626005, "priest": 626004,
                    "shaman": 626006, "mage": 626001, "warlock": 626007, "druid": 625999}
#: An unknown character is retried sooner: it appears once it reaches level 10.
MISSING_CHARACTER_TTL = 3600


class NotFound(Exception):
    """A 404: no such character, or no such resource for Forever."""


class BadNamespace(Exception):
    """A 403 from the API: the namespace was not recognised."""


class BattleNetClient:
    """Fetches and caches Forever character profiles."""

    def __init__(self, cache_manager, logger: Optional[logging.Logger], plugin_id: str,
                 client_id: str = "", client_secret: str = "", region: str = "us",  # nosec B107 - blank means "no keys"
                 timeout: float = 15.0, session: Optional[requests.Session] = None):
        """``client_id``/``client_secret`` may be blank: the client then serves only cached
        data and keyless icons (:meth:`file_icon`). ``session`` is injectable for tests."""
        self.cache = cache_manager
        self.logger = logger or logging.getLogger(__name__)
        self.plugin_id = plugin_id
        self.client_id = client_id
        self.client_secret = client_secret
        self.region = region if region in REGIONS else "us"
        self.timeout = float(timeout)
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._token: Optional[str] = None
        self._token_expires = 0.0
        self._last_error_log: Dict[str, float] = {}
        self.last_error: Optional[str] = None

    # ------------------------------------------------------------------
    # plumbing
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        """Battle.net keys are set, so profile requests can be made."""
        return bool(self.client_id and self.client_secret)

    @property
    def namespace(self) -> str:
        """The profile namespace for the configured region."""
        return f"profile-forever-{self.region}"

    def key(self, *parts: Any) -> str:
        """A cache key in this plugin's namespace, e.g. ``wow-forever:char:thrak-ironhide:summary``."""
        return ":".join([self.plugin_id] + [str(p) for p in parts])

    def read(self, key: str) -> Optional[Dict[str, Any]]:
        """The cached ``{"fetched_at", "data"}`` entry for ``key``, however old, or None."""
        try:
            entry = self.cache.get(key, max_age=None)
        except TypeError:  # an old cache without the max_age keyword
            entry = self.cache.get(key)
        except Exception as exc:  # noqa: BLE001 - a corrupt entry is a miss
            self.logger.debug("Cache read failed for %s: %s", key, exc)
            return None
        if isinstance(entry, dict) and "fetched_at" in entry and "data" in entry:
            return entry
        return None

    def write(self, key: str, data: Any, now: Optional[float] = None) -> None:
        """Cache ``data`` under ``key``, stamped with the fetch time."""
        try:
            self.cache.set(key, {"fetched_at": time.time() if now is None else now, "data": data})
        except Exception as exc:  # noqa: BLE001 - failing to cache is not fatal
            self.logger.debug("Cache write failed for %s: %s", key, exc)

    def cached(self, key: str, max_age: float, fetch: Callable[[], Any], now: Optional[float] = None) -> Any:
        """Fresh cached data, else a fetch, else the last good copy (or None)."""
        now = time.time() if now is None else now
        entry = self.read(key)
        if entry is not None and now - float(entry.get("fetched_at") or 0) < max_age:
            return entry["data"]
        try:
            data = fetch()
        except NotFound:
            raise
        except Exception as exc:  # noqa: BLE001 - network and parse errors alike
            self._log_error(key, exc)
            return entry["data"] if entry is not None else None
        if data is None:
            return entry["data"] if entry is not None else None
        self.write(key, data, now)
        return data

    def fetched_at(self, key: str) -> Optional[float]:
        """When ``key`` was last fetched, or None if never."""
        entry = self.read(key)
        return float(entry["fetched_at"]) if entry else None

    def _log_error(self, key: str, exc: Exception) -> None:
        """Warn about a failing source at most every ten minutes."""
        self.last_error = str(exc)
        family = key.split(":")[1] if ":" in key else key
        now = time.time()
        if now - self._last_error_log.get(family, 0.0) >= 600:
            self._last_error_log[family] = now
            self.logger.warning("Battle.net %s failed: %s", family, exc)

    # ------------------------------------------------------------------
    # auth
    # ------------------------------------------------------------------

    def token(self) -> Optional[str]:
        """A client-credentials access token, kept until shortly before it expires."""
        now = time.time()
        if self._token and now < self._token_expires - 60:
            return self._token
        if not self.configured:
            return None
        resp = self.session.post(TOKEN_URL, data={"grant_type": "client_credentials"},
                                 auth=(self.client_id, self.client_secret), timeout=self.timeout)
        if resp.status_code in (400, 401):
            raise PermissionError("Battle.net rejected the client id/secret (check them at develop.battle.net)")
        resp.raise_for_status()
        body = resp.json()
        self._token = str(body.get("access_token") or "")
        self._token_expires = now + float(body.get("expires_in") or 3600)
        return self._token or None

    def get(self, path: str, namespace: Optional[str] = None) -> Any:
        """GET an API path as JSON. Raises NotFound (404), BadNamespace (403) or requests' errors.

        The access token goes only to ``{region}.api.blizzard.com``; the client
        id and secret only to the OAuth token endpoint (see :meth:`token`).
        """
        token = self.token()
        if not token:
            raise PermissionError("No Battle.net credentials")
        url = API_HOST.format(region=self.region) + path
        resp = self.session.get(url, params={"namespace": namespace or self.namespace, "locale": "en_US"},
                                headers={"Authorization": f"Bearer {token}"}, timeout=self.timeout)
        if resp.status_code == 404:
            raise NotFound(path)
        if resp.status_code == 403:
            raise BadNamespace(f"{namespace or self.namespace} was refused (403)")
        if resp.status_code == 401:
            self._token = None  # expired early; the next call fetches a new one
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # characters
    # ------------------------------------------------------------------

    @staticmethod
    def character_path(name: str, surname: str) -> str:
        """The realmless profile path, URL-quoted: ``/profile/wow/character/thrak-ironhide``."""
        slug = "-".join(p.strip().lower() for p in (name, surname) if p and p.strip())
        return "/profile/wow/character/" + quote(slug, safe="-")

    def character(self, name: str, surname: str, max_age: float = 900,
                  subresources: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
        """``{"summary", "equipment", "reputations", "professions", "pvp-summary", "fetched_at"}``.

        Any part may be None (unknown character, missing resource, offline
        with nothing cached). Never raises.
        """
        ck = "-".join(p.strip().lower() for p in (name, surname) if p)
        base = self.character_path(name, surname)
        out: Dict[str, Any] = {"summary": None, "fetched_at": None}
        if not self.configured and self.read(self.key("char", ck, "summary")) is None:
            return out
        out["summary"] = self._part(ck, "summary", base, max_age)
        out["fetched_at"] = self.fetched_at(self.key("char", ck, "summary"))
        if out["summary"] is None:
            return out
        for sub, age in SUBRESOURCES.items():
            if subresources is not None and not subresources.get(sub, True):
                continue
            out[sub] = self._part(ck, sub, f"{base}/{sub}", max(age, max_age))
        return out

    def _part(self, ck: str, part: str, path: str, max_age: float) -> Any:
        """One part of a character (summary or a sub-resource), via the cache and the missing-list."""
        key = self.key("char", ck, part)
        missing_key = self.key("missing", ck, part)
        missing = self.read(missing_key)
        now = time.time()
        ttl = MISSING_CHARACTER_TTL if part == "summary" else MISSING_TTL
        if missing is not None and now - float(missing["fetched_at"]) < ttl:
            entry = self.read(key)
            return entry["data"] if entry else None
        if not self.configured:
            entry = self.read(key)
            return entry["data"] if entry else None
        try:
            return self.cached(key, max_age, lambda: self.get(path), now)
        except NotFound:
            self.write(missing_key, True, now)
            if part == "summary":
                self._log_error(key, NotFound(
                    f"{path} not found (Forever lists a character from level 10, after a logout)"))
            return None

    # ------------------------------------------------------------------
    # official icons (Game Data API media)
    # ------------------------------------------------------------------

    def static_namespace(self, summary: Optional[Dict[str, Any]]) -> str:
        """Forever's versioned static namespace, read from a profile link, e.g. ``static-1.60.1_70399-forever-us``."""
        for field in ("character_class", "race"):
            href = str((((summary or {}).get(field) or {}).get("key") or {}).get("href") or "")
            m = re.search(r"namespace=(static-[\w.\-]+)", href)
            if m:
                return m.group(1)
        return f"static-classic1x-{self.region}"

    def icon(self, kind: str, ident: Any, namespace: str) -> Optional[str]:
        """An official icon (base64 image bytes) for ``kind`` = ``playable-class`` or ``item``, cached for a month.

        Displayed only on the user's own panel, fetched with their own API client; never bundled.
        """
        key = self.key("icon", kind, ident)
        missing_key = self.key("missing", "icon", kind, ident)
        now = time.time()
        missing = self.read(missing_key)
        if not self.configured or (missing is not None and now - float(missing["fetched_at"]) < MISSING_TTL):
            entry = self.read(key)
            return entry["data"] if entry else None

        def fetch() -> Optional[str]:
            # Ask the Game Data API for the icon's URL, then download it from the icon server.
            media = self.get(f"/data/wow/media/{kind}/{ident}", namespace)
            url = next((a.get("value") for a in (media or {}).get("assets") or []
                        if isinstance(a, dict) and a.get("key") == "icon"), None)
            return self._download(str(url)) if url else None

        try:
            return self.cached(key, ICON_TTL, fetch, now)
        except NotFound:
            self.write(missing_key, True, now)
            return None

    def file_icon(self, file_id: Any) -> Optional[str]:
        """An official icon by the game's icon file number, straight from Blizzard's public icon
        server (no API key needed), cached for a month. Displayed only on the user's own panel."""
        try:
            fid = int(file_id)
        except (TypeError, ValueError):
            return None
        if fid <= 0:
            return None
        key = self.key("icon", "file", fid)
        missing_key = self.key("missing", "icon", "file", fid)
        now = time.time()
        missing = self.read(missing_key)
        if missing is not None and now - float(missing["fetched_at"]) < MISSING_TTL:
            entry = self.read(key)
            return entry["data"] if entry else None

        def fetch() -> Optional[str]:
            # Forever's icon server names icons by file number: no API call, no key.
            data = self._download(f"{RENDER_HOST}forever-{self.region}/icons/56/{fid}.jpg")
            if data is None:
                self.write(missing_key, True, now)
            return data

        return self.cached(key, ICON_TTL, fetch, now)

    def _download(self, url: str) -> Optional[str]:
        """Image bytes (base64) from Blizzard's icon server; None for anything else or a missing icon."""
        if not url.startswith(RENDER_HOST):
            return None
        resp = self.session.get(url, timeout=self.timeout)
        if resp.status_code in (403, 404):  # the icon server answers 403 for a file it doesn't have
            return None
        resp.raise_for_status()
        body = resp.content
        if not body or len(body) > ICON_MAX_BYTES or not resp.headers.get("content-type", "image").startswith("image"):
            return None
        return base64.b64encode(body).decode("ascii")

    def close(self) -> None:
        """Close the HTTP session (plugin cleanup)."""
        try:
            self.session.close()
        except Exception as exc:  # noqa: BLE001 - shutting down; nothing useful to do but note it
            self.logger.debug("closing the HTTP session failed: %s", exc)
