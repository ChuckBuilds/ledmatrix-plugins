"""Spotify logins that expire, limits, and outages, against a local stand-in.

The stand-in is a real HTTP server, so spotipy's own retry and token handling
is part of what is tested.
"""
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR))
if os.environ.get("LEDMATRIX_CORE"):
    sys.path.insert(0, os.environ["LEDMATRIX_CORE"])

pytest.importorskip("spotipy")

import spotify_client  # noqa: E402

PLAYING = {"is_playing": True, "progress_ms": 1, "item": {"name": "Song", "artists": []}}
SCOPE = "user-read-currently-playing user-read-playback-state"


@pytest.fixture
def spotify(tmp_path, monkeypatch):
    """`api` and `token` are (status, headers, body); `calls` lists requests."""
    fake = SimpleNamespace(api=(200, {}, PLAYING), calls=[],
                           token=(200, {}, {"access_token": "new", "expires_in": 3600}))

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self, reply):
            status, headers, body = reply() if callable(reply) else reply
            data = json.dumps(body).encode()
            self.send_response(status)
            for key, value in {"Content-Length": len(data), **headers}.items():
                self.send_header(key, str(value))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            fake.calls.append("api")
            fake.bearer = self.headers["Authorization"]
            self._answer(fake.api)

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            fake.calls.append("token")
            fake.on_token()
            self._answer(fake.token)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"

    fake.on_token = lambda: None
    fake.login = tmp_path / "spotify_auth.json"
    fake.secrets = secrets = tmp_path / "config_secrets.json"
    secrets.write_text(json.dumps({"ledmatrix-music": {
        "spotify_client_id": "unused", "spotify_client_secret": "unused"}}))
    monkeypatch.setattr(spotify_client, "SECRETS_PATH", str(secrets))
    monkeypatch.setattr(spotify_client, "SPOTIFY_AUTH_CACHE_PATH", str(fake.login))
    monkeypatch.setattr(spotify_client.SpotifyOAuth, "OAUTH_TOKEN_URL", url + "token")

    session = spotify_client._session

    def local_session():
        s = session()
        s.mount("http://", s.adapters["https://"])
        return s

    monkeypatch.setattr(spotify_client, "_session", local_session)
    original = spotify_client.spotipy.Spotify.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.prefix = url

    monkeypatch.setattr(spotify_client.spotipy.Spotify, "__init__", init)

    def save(expires_in=3600):
        fake.login.write_text(json.dumps({
            "access_token": "old", "refresh_token": "refresh", "scope": SCOPE,
            "expires_at": int(time.time()) + expires_in}))
        os.utime(fake.login, ns=(time.time_ns(), time.time_ns() + len(fake.calls) + 1))

    fake.save = save
    fake.client = lambda: spotify_client.SpotifyClient(logger=mock.Mock())
    save()
    yield fake
    server.shutdown()
    server.server_close()


def _warnings(client):
    logged = [c.args[1] % c.args[2:] for c in client._log.log.call_args_list
              if c.args[0] == spotify_client.logging.WARNING]
    return logged + [c.args[0] % c.args[1:] for c in client._log.warning.call_args_list]


def test_a_working_login_plays(spotify):
    c = spotify.client()
    assert spotify.calls == []  # nothing is asked until the first poll
    assert c.get_current_track()["item"]["name"] == "Song"
    assert spotify.calls == ["api"]


def test_an_expired_login_is_asked_about_once_then_a_new_one_is_picked_up(spotify):
    spotify.save(expires_in=-10)
    working, spotify.token = spotify.token, (400, {}, {"error": "invalid_grant"})
    c = spotify.client()
    for _ in range(5):
        assert c.get_current_track() is None
    assert spotify.calls == ["token"]
    assert c.login_required and not c.is_authenticated()
    assert len(_warnings(c)) == 1 and "6 months" in _warnings(c)[0]

    spotify.token = working
    spotify.save()
    assert c.get_current_track()["item"]["name"] == "Song"
    assert not c.login_required


@pytest.mark.parametrize("body, words", [
    ({"error": {"status": 429, "message": "Too many requests", "reason": "QUOTA_EXCEEDED"}}, "quota"),
    ({"error": {"status": 429, "message": "Too many requests"}}, "limiting"),
])
def test_a_limit_is_waited_out_without_blocking(spotify, body, words):
    spotify.api = (429, {"Retry-After": 3600}, body)
    c = spotify.client()
    started = time.monotonic()
    for _ in range(5):
        assert c.get_current_track() is None
    assert time.monotonic() - started < 3
    assert spotify.calls == ["api"]
    assert 3590 < c._next_call_at - time.monotonic() <= 3600
    assert not c.login_required
    assert 3590 < c.limited_for() <= 3600
    assert len(_warnings(c)) == 1 and words in _warnings(c)[0]

    spotify.api, c._next_call_at = (200, {}, PLAYING), 0
    assert c.limited_for() == 1  # still limited until a request works
    assert c.get_current_track() and c._failures == 0
    assert c.limited_for() is None


def test_a_login_saved_while_the_old_one_is_failing_is_used(spotify):
    """The failure is about the login that was sent, not the one now on disk."""
    spotify.save(expires_in=-10)
    spotify.token = (400, {}, {"error": "invalid_grant"})
    spotify.on_token = spotify.save
    c = spotify.client()
    assert c.get_current_track() is None and c.login_required
    assert c.get_current_track()["item"]["name"] == "Song"
    assert spotify.calls == ["token", "api"]


def test_a_secret_changed_while_all_is_well_is_used_once_it_matters(spotify):
    c = spotify.client()
    assert c.get_current_track()
    config = json.loads(spotify.secrets.read_text())
    config["ledmatrix-music"]["spotify_client_secret"] = "changed"
    spotify.secrets.write_text(json.dumps(config))
    os.utime(spotify.secrets, ns=(1, 1))
    spotify.save(expires_in=-10)
    working, spotify.token = spotify.token, (400, {}, {"error": "invalid_client"})
    assert c.get_current_track() is None
    spotify.token = working
    assert c.get_current_track()["item"]["name"] == "Song"
    assert c.client_secret == "changed"


def test_renewing_the_login_ourselves_is_not_a_change(spotify):
    """Otherwise the first failure after each hourly renewal is retried at once."""
    spotify.save(expires_in=-10)
    spotify.api = (429, {"Retry-After": 3600}, {"error": {"status": 429}})
    c = spotify.client()
    for _ in range(4):
        assert c.get_current_track() is None
    assert spotify.calls == ["token", "api"]


def test_a_new_login_does_not_cut_a_limit_short_but_another_app_does(spotify):
    spotify.api = (429, {"Retry-After": 3600}, {"error": {"status": 429}})
    c = spotify.client()
    c.get_current_track()
    spotify.save()
    for _ in range(3):
        assert c.get_current_track() is None
    assert spotify.calls == ["api"] and c.limited_for() > 3500

    spotify.api = (200, {}, PLAYING)
    config = json.loads(spotify.secrets.read_text())
    config["ledmatrix-music"]["spotify_client_id"] = "another-app"
    spotify.secrets.write_text(json.dumps(config))
    os.utime(spotify.secrets, ns=(1, 1))
    assert c.get_current_track()["item"]["name"] == "Song"
    assert c.limited_for() is None


def test_a_stalled_renewal_gives_up(spotify, monkeypatch):
    c = spotify.client()
    assert c.sp.auth_manager.requests_timeout == 10
    c.sp.auth_manager.requests_timeout = 0.2
    spotify.save(expires_in=-10)
    spotify.on_token = lambda: time.sleep(1)
    started = time.monotonic()
    assert c.get_current_track() is None
    assert time.monotonic() - started < 0.9
    assert c._failures == 1 and not c.login_required


def test_a_token_refused_early_is_renewed(spotify):
    """A Pi has no clock of its own; a wrong one makes an old token look valid."""
    spotify.api = lambda: ((200, {}, PLAYING) if spotify.bearer == "Bearer new"
                           else (401, {}, {"error": {"status": 401, "message": "expired"}}))
    c = spotify.client()
    assert c.get_current_track()["item"]["name"] == "Song"
    assert spotify.calls == ["api", "token", "api"]


def test_access_removed_by_the_user_needs_a_new_login(spotify):
    spotify.api = (401, {}, {"error": {"status": 401, "message": "revoked"}})
    spotify.token = (400, {}, {"error": "invalid_grant"})
    c = spotify.client()
    assert c.get_current_track() is None
    assert c.login_required


@pytest.mark.parametrize("token, words", [
    ((400, {}, {"error": "invalid_client"}), "client ID"),
    ((503, {}, {"error": "server_error"}), "renew"),
])
def test_other_token_errors_do_not_ask_for_a_new_login(spotify, token, words):
    spotify.save(expires_in=-10)
    spotify.token = token
    c = spotify.client()
    c.get_current_track()
    assert not c.login_required and c._failures == 1
    assert c.limited_for() is None
    assert words in _warnings(c)[0]


def test_an_outage_at_startup_recovers_and_is_logged_once(spotify):
    c = spotify.client()
    waits = []
    with mock.patch.object(c.sp, "current_playback",
                           side_effect=spotify_client.requests.exceptions.ConnectionError("down")):
        for _ in range(9):
            c._next_call_at = 0
            assert c.get_current_track() is None
            waits.append(round(c._next_call_at - time.monotonic()))
    assert waits[:3] == [5, 10, 20] and waits[-1] == 300
    assert len(_warnings(c)) == 1
    c._next_call_at = 0
    assert c.get_current_track()["item"]["name"] == "Song"


def test_no_saved_login_never_prompts(spotify):
    spotify.login.unlink()
    with mock.patch("builtins.input", side_effect=AssertionError("prompted")):
        c = spotify.client()
        assert c.get_current_track() is None
        assert c.login_required
        # Saved for other permissions: spotipy treats it as no login at all.
        spotify.login.write_text(json.dumps({"access_token": "a", "refresh_token": "r",
                                             "scope": "other", "expires_at": 0}))
        assert c.get_current_track() is None
        assert c.login_required
    assert spotify.calls == []


def test_a_refused_account_is_explained(spotify):
    spotify.api = (403, {}, {"error": {"status": 403, "message": "not registered"}})
    c = spotify.client()
    c.get_current_track()
    assert not c.login_required and "Premium" in _warnings(c)[0]


def _panel(width):
    """A plugin with nothing playing, and a function returning the lines it draws."""
    manager = pytest.importorskip("manager", reason="needs the LEDMatrix core")
    p = manager.MusicPlugin.__new__(manager.MusicPlugin)
    p.logger, p.enabled, p.config = mock.Mock(), True, {}
    p.preferred_source, p.ytm = "spotify", None
    p.spotify = SimpleNamespace(login_required=False, limited_for=lambda: None)
    p.track_info_lock, p._album_art_lock = threading.Lock(), threading.Lock()
    p.current_track_info = None
    p.is_music_display_active, p._needs_immediate_full_refresh = True, False
    p.is_currently_showing_nothing_playing = False
    p._nothing_playing_since_ts = None
    p.album_art_image = p.last_album_art_url = None
    p.last_periodic_refresh_time = time.time()
    p.ytm_event_data_queue = manager.queue.Queue(maxsize=1)
    dm = p.display_manager = mock.Mock()
    dm.matrix = SimpleNamespace(width=width, height=32)
    dm.get_text_width.side_effect = lambda text, font: 8 * len(text)

    def drawn():
        dm.draw_text.reset_mock()
        p.display()
        return [c.args[0] for c in dm.draw_text.call_args_list]

    return p, drawn


def test_the_panel_says_to_sign_in_and_then_stops_saying_it():
    """Redrawn on the change, not only when the idle screen first appears."""
    p, drawn = _panel(64)
    p.spotify.login_required = True
    assert drawn() == ["Spotify", "Sign in"]
    assert drawn() == []
    p.spotify.login_required = False
    assert "".join(drawn()).startswith("Noth")


@pytest.mark.parametrize("width, wait, lines", [
    (128, 5, ["Spotify limit", "Retry in 1m"]),
    (128, 45 * 60, ["Spotify limit", "Retry in 45m"]),
    (128, 59.5 * 60, ["Spotify limit", "Retry in 1h"]),
    (128, 11.2 * 3600, ["Spotify limit", "Retry in 12h"]),
    (64, 45 * 60, ["Spotify", "Limited"]),
])
def test_the_panel_says_when_spotify_is_limiting_requests(width, wait, lines):
    p, drawn = _panel(width)
    p.spotify.limited_for = lambda: wait
    assert drawn() == lines
    assert drawn() == []  # not redrawn until the text changes
    p.spotify.limited_for = lambda: None
    assert "".join(drawn()).startswith("Noth")
