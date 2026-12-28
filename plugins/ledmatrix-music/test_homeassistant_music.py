"""Home Assistant as a music source, against a real HTTP server."""

import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("LEDMATRIX_CORE", str(HERE.parents[2] / "LEDMatrix"))]
pytest.importorskip("src.plugin_system.base_plugin")

import manager  # noqa: E402
from homeassistant_music import HomeAssistantClient  # noqa: E402

A, B = "media_player.a", "media_player.b"


def song(title="Song", state="playing", **attributes):
    a = {"media_title": title, "media_artist": "Artist", "media_album_name": "Album",
         "media_content_type": "music", "media_duration": 200, "media_position": 30,
         "media_position_updated_at": datetime.now(timezone.utc).isoformat(),
         "entity_picture": "/api/media_player_proxy/media_player.a?token=key&cache=1"}
    a.update(attributes)
    return {"state": state, "attributes": {k: v for k, v in a.items() if v is not None}}


class Server:
    def __init__(self):
        self.states, self.calls, self.status, self.clock = {}, [], 200, timedelta()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def date_time_string(self, timestamp=None):
                return super().date_time_string(time.time() + outer.clock.total_seconds())

            def do_GET(self):
                outer.calls.append((self.path, self.headers.get("Authorization")))
                name = self.path.rpartition("/")[2]
                if "media_player_proxy" in self.path:
                    status, body = 200, b"cover"
                elif self.headers.get("Authorization") != "Bearer good":
                    status, body = 401, b"401: Unauthorized"
                elif outer.status != 200:
                    status, body = outer.status, b"oops"
                elif name == "states":
                    status, body = 200, json.dumps(
                        [dict(s, entity_id=i) for i, s in outer.states.items()]).encode()
                elif name in outer.states:
                    status, body = 200, json.dumps(outer.states[name]).encode()
                else:
                    status, body = 404, b'{"message": "Entity not found."}'
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.http.server_port
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.02},
                         daemon=True).start()

    def client(self, players=(A, B), token="good"):
        return HomeAssistantClient(self.url + "/", token, list(players))


@pytest.fixture
def ha():
    server = Server()
    yield server
    server.http.shutdown()
    server.http.server_close()


def test_reads_every_detail(ha):
    ha.states[A] = song()
    t = ha.client().get_current_track()
    assert (t["title"], t["artist"], t["album"], t["is_playing"]) == ("Song", "Artist", "Album", True)
    assert t["duration_ms"] == 200000 and 29000 <= t["progress_ms"] <= 32000
    assert t["album_art_url"] == ha.url + "/api/media_player_proxy/media_player.a?token=key&cache=1"


def test_the_first_player_in_the_list_wins(ha):
    ha.states = {A: song("First"), B: song("Second")}
    assert ha.client().get_current_track()["title"] == "First"
    assert ha.client([B, A]).get_current_track()["title"] == "Second"
    ha.states[A]["state"] = "paused"
    assert ha.client().get_current_track()["title"] == "Second"


@pytest.mark.parametrize("state", [
    song(state="paused"), song(state="idle"), song(title=None),
    song(media_content_type="video"), song(media_content_type="tvshow"),
    song(media_content_type=None, media_artist=None),
])
def test_what_is_not_music_playing_is_ignored(ha, state):
    ha.states[A] = state
    assert ha.client([A]).get_current_track() is None


def test_players_that_leave_details_out(ha):
    ha.states[A] = song(media_content_type=None)
    assert ha.client([A]).get_current_track()["title"] == "Song"
    ha.states[A] = song("Radio", media_artist=None, media_album_name=None, media_duration=None,
                        media_position=None, entity_picture=None)
    t = ha.client([A]).get_current_track()
    assert (t["artist"], t["album"], t["album_art_url"], t["duration_ms"]) == ("", "", None, 0)
    ha.states[A] = song(media_position=None)
    assert ha.client([A]).get_current_track()["duration_ms"] == 0, "a bar stuck at the start"


def test_progress_counts_from_when_it_was_reported(ha):
    ago = lambda s: (datetime.now(timezone.utc) - timedelta(seconds=s)).isoformat()  # noqa: E731
    ha.states[A] = song(media_position_updated_at=ago(60))
    assert 89000 <= ha.client([A]).get_current_track()["progress_ms"] <= 92000
    ha.states[A] = song(media_position_updated_at=ago(9999))
    assert ha.client([A]).get_current_track()["progress_ms"] == 200000
    # Home Assistant's clock is an hour off ours; only its own matters.
    ha.clock = timedelta(hours=1)
    ha.states[A] = song(media_position_updated_at=ago(60 - 3600))
    assert 89000 <= ha.client([A]).get_current_track()["progress_ms"] <= 92000


def test_a_misspelled_player_does_not_hide_the_others(ha, caplog):
    ha.states[B] = song()
    c = ha.client(["media_player.typo", B])
    with caplog.at_level(logging.WARNING):
        assert [c.get_current_track()["title"] for _ in range(3)] == ["Song"] * 3
    assert caplog.text.count("media_player.typo") == 1


def test_a_refused_token_is_not_repeated(ha, caplog):
    c = ha.client(token="bad")
    with caplog.at_level(logging.WARNING):
        assert [c.get_current_track() for _ in range(4)] == [None] * 4
    assert len(ha.calls) == 1 and c.token_refused
    assert c._next_call_at - time.monotonic() > 3000
    assert "refused the access token" in caplog.text and "bad" not in caplog.text


def test_recovers_after_an_outage(ha, caplog):
    ha.states[A], ha.status = song(), 502
    c = ha.client([A])
    with caplog.at_level(logging.INFO):
        assert c.get_current_track() is None and c.get_current_track() is None
        assert len(ha.calls) == 1 and not c.token_refused
        ha.status, c._next_call_at = 200, 0
        assert c.get_current_track()["title"] == "Song"
    assert "HTTP 502" in caplog.text and "answering again" in caplog.text
    down = HomeAssistantClient("http://127.0.0.1:9", "good", [A])
    assert down.get_current_track() is None and down._failures == 1


def test_missing_settings(ha, caplog):
    ha.states = {A: song(), B: song(state="unavailable"), "light.x": {"state": "on"}}
    with caplog.at_level(logging.WARNING):
        for c in (HomeAssistantClient(None, None, None), HomeAssistantClient(ha.url, "", [A])):
            assert c.get_current_track() is None and not c.is_configured()
        assert ha.calls == []
        c = ha.client([])
        assert [c.get_current_track() for _ in range(3)] == [None] * 3
    assert len(ha.calls) == 1
    assert "Available: media_player.a\n" in caplog.text
    assert HomeAssistantClient(ha.url, "good", " %s, %s ," % (A, B)).players == [A, B]


# --- in the plugin ---------------------------------------------------------

@pytest.fixture
def plugin(ha):
    from src.plugin_system.testing import MockCacheManager, MockDisplayManager, MockPluginManager
    config = {"enabled": True, "preferred_source": "homeassistant", "ha_base_url": ha.url,
              "ha_token": "good", "ha_players": [A]}
    p = manager.MusicPlugin("ledmatrix-music", config, MockDisplayManager(128, 32),
                            MockCacheManager(), MockPluginManager())
    p.polling_interval = 0.05
    yield p
    p.cleanup()


def wait_for(check):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_plugin_follows_a_song_and_stops(ha, plugin):
    ha.states[A] = song()
    plugin.update()
    assert wait_for(lambda: plugin._album_art_bytes == b"cover")
    assert plugin.current_track_info["title"] == "Song" and plugin.has_live_content()
    art = [auth for path, auth in ha.calls if "proxy" in path]
    assert art == [None], "the access token is not for pictures"
    ha.states[A] = song("Next")
    assert wait_for(lambda: plugin.current_track_info["title"] == "Next")
    ha.states[A] = song(state="paused")
    assert wait_for(lambda: plugin.current_track_info["title"] == "Nothing Playing")
    assert not plugin.has_live_content()


def test_plugin_says_what_is_wrong_and_takes_new_settings(ha, plugin):
    ha.states[A] = song()
    plugin.on_config_change(dict(plugin.config, ha_token="bad"))
    plugin.polling_interval = 0.05
    plugin.update()
    assert wait_for(lambda: plugin._idle_message() == ("HA token", "Refused"))
    plugin.on_config_change(dict(plugin.config, ha_token=""))
    assert plugin._idle_message() == ("HA", "Set up")
    plugin.on_config_change(dict(plugin.config, ha_token="good"))
    assert wait_for(lambda: (plugin.current_track_info or {}).get("title") == "Song")


def test_a_failed_picture_does_not_log_its_key(plugin, caplog):
    with caplog.at_level(logging.ERROR):
        assert plugin._fetch_album_art_bytes("http://127.0.0.1:9/p?token=key") is None
    assert "127.0.0.1:9/p" in caplog.text and "key" not in caplog.text
