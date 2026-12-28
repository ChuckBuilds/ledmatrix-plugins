"""Now playing from Home Assistant's media players.

Reads the players the user picked, in order, and reports the first one that is
playing music. Only called from the plugin's polling thread.
"""

import logging
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin

import requests

_TIMEOUT = 4  # seconds


def _seconds(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class HomeAssistantClient:
    _BACKOFF_BASE = 5.0   # seconds, after the first failure
    _BACKOFF_MAX = 60.0
    # Home Assistant reports every refused token to its owner, and can be set to
    # ban the sender. New settings make a new client, which tries at once.
    _REFUSED_WAIT = 3600.0

    def __init__(self, base_url, token, players, logger=None):
        self._log = logger or logging.getLogger(__name__)
        self.base_url = (base_url or "").strip().rstrip("/")
        self._token = (token or "").strip()
        if isinstance(players, str):
            players = players.split(",")
        self.players = [p.strip() for p in players or [] if isinstance(p, str) and p.strip()]
        self.token_refused = False
        self._session = requests.Session()
        self._failures = 0
        self._next_call_at = 0.0
        self._problem = None
        self._missing = set()
        self._listed = False

    def is_configured(self):
        return bool(self.base_url and self._token and self.players)

    def get_current_track(self):
        """The first chosen player that is playing music, or None."""
        if not (self.base_url and self._token):
            self._say("Home Assistant is not set up: add its URL and an access token "
                      "in the plugin's settings.")
            return None
        if time.monotonic() < self._next_call_at:
            return None
        try:
            if not self.players:
                self._list_players()
                return None
            track = None
            for entity_id in self.players:
                track = self._read(entity_id)
                if track:
                    break
        except (requests.RequestException, ValueError) as e:
            self._back_off(e)
            return None
        if self._problem:
            self._log.info("Home Assistant is answering again.")
        self._failures, self._problem, self.token_refused = 0, None, False
        return track

    def _get(self, path):
        response = self._session.get(
            self.base_url + path, timeout=_TIMEOUT,
            headers={"Authorization": f"Bearer {self._token}"})
        if response.status_code != 404:
            response.raise_for_status()
        return response

    def _read(self, entity_id):
        response = self._get("/api/states/" + quote(entity_id, safe=""))
        if response.status_code == 404:
            if entity_id not in self._missing:
                self._missing.add(entity_id)
                self._log.warning("Home Assistant has no player called %s; check the "
                                  "player list in the plugin's settings.", entity_id)
            return None
        self._missing.discard(entity_id)
        state = response.json()
        if not isinstance(state, dict):
            raise ValueError("unexpected answer from Home Assistant")
        return self._track(state, response.headers.get("Date"))

    def _track(self, state, server_date):
        a = state.get("attributes") or {}
        title, artist = a.get("media_title"), a.get("media_artist")
        kind = a.get("media_content_type")
        if state.get("state") != "playing" or not title:
            return None
        # TVs report films and videos here too. Some players give no type.
        if kind != "music" and (kind or not artist):
            return None
        duration = _seconds(a.get("media_duration")) or 0
        position = self._position(a, server_date)
        if position is None:
            duration = position = 0  # no progress bar rather than one stuck at the start
        elif duration:
            position = min(position, duration)
        art = a.get("entity_picture")
        return {
            "source": "Home Assistant",
            "title": str(title),
            "artist": str(artist or a.get("media_album_artist") or ""),
            "album": str(a.get("media_album_name") or ""),
            # A path on Home Assistant that carries its own key, or a full URL.
            # Either way it is fetched without the access token.
            "album_art_url": urljoin(self.base_url + "/", art) if art else None,
            "duration_ms": int(duration * 1000),
            "progress_ms": int(position * 1000),
            "is_playing": True,
        }

    @staticmethod
    def _position(a, server_date):
        """Home Assistant gives the position as of a past moment, not now."""
        position = _seconds(a.get("media_position"))
        if position is None:
            return None
        try:
            then = datetime.fromisoformat(a["media_position_updated_at"].replace("Z", "+00:00"))
            # Its own clock, so the display's clock does not have to agree.
            now = parsedate_to_datetime(server_date) if server_date else datetime.now(timezone.utc)
            position += max(0.0, (now - then).total_seconds())
        except (KeyError, AttributeError, TypeError, ValueError):
            pass
        return max(0.0, position)

    def _list_players(self):
        """No player chosen yet: say once which ones there are."""
        if self._listed:
            return
        states = self._get("/api/states").json()
        names = sorted(s["entity_id"] for s in states
                       if s.get("entity_id", "").startswith("media_player.")
                       and s.get("state") != "unavailable")
        self._listed = True
        self._log.warning("No Home Assistant players chosen. Add some to the player list in "
                          "the plugin's settings. Available: %s", ", ".join(names) or "none")

    def _say(self, problem):
        if problem != self._problem:
            self._problem = problem
            self._log.warning(problem)

    def _back_off(self, error):
        """Leave Home Assistant alone for a while, and say why once per problem."""
        self._failures += 1
        status = getattr(getattr(error, "response", None), "status_code", None)
        self.token_refused = status in (401, 403)
        wait = min(self._BACKOFF_BASE * 2 ** min(self._failures - 1, 16), self._BACKOFF_MAX)
        self._next_call_at = time.monotonic() + (self._REFUSED_WAIT if self.token_refused else wait)
        if self.token_refused:
            self._say("Home Assistant refused the access token. Create a new one in your "
                      "Home Assistant profile and save it in the plugin's settings.")
        else:
            self._say("Cannot read from Home Assistant at %s (%s); trying again."
                      % (self.base_url, f"HTTP {status}" if status else type(error).__name__))
