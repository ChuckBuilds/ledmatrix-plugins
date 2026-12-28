"""YTM Desktop 2.1.0 support: mDNS discovery, inline album art, auth results."""
import base64
import json
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR))
if os.environ.get("LEDMATRIX_CORE"):
    sys.path.insert(0, os.environ["LEDMATRIX_CORE"])

pytest.importorskip("socketio")

import authenticate_ytm  # noqa: E402
import ytm_client  # noqa: E402
import ytm_discovery  # noqa: E402

CONFIGURED = "http://10.0.0.5:9863"
MOVED = "http://10.0.0.9:9863"
PLACEHOLDER = "unused-by-this-test"


# ---- choosing an address

def test_an_unreachable_first_address_is_skipped():
    """YTM Desktop lists VPN and point-to-point interfaces first or last alike."""
    with mock.patch.object(ytm_discovery, "_is_companion",
                           lambda url: "10.0.0.9" in url):
        assert ytm_discovery._first_reachable(["10.99.0.2", "10.0.0.9"], 9863) == MOVED
        assert ytm_discovery._first_reachable(["10.99.0.2"], 9863) is None
        assert ytm_discovery._first_reachable([], 9863) is None


@pytest.mark.parametrize("body", [[], None, {}, {"apiVersions": None}, {"apiVersions": ["v2"]}])
def test_something_else_on_the_port_is_not_a_companion(body):
    response = SimpleNamespace(json=lambda: body)
    with mock.patch.object(ytm_discovery.requests, "get", return_value=response):
        assert ytm_discovery._is_companion(CONFIGURED) is False


def test_without_zeroconf_nothing_is_found():
    with mock.patch.object(ytm_discovery, "Zeroconf", None):
        assert ytm_discovery.discover() == []


def test_every_advertised_address_is_probed():
    """A host with many container bridges can list the LAN address last."""
    addresses = [f"172.17.{n}.1" for n in range(40)] + ["10.0.0.9"]
    with mock.patch.object(ytm_discovery, "_is_companion", lambda url: url == MOVED):
        assert ytm_discovery._first_reachable(addresses, 9863) == MOVED


# ---- the client following the computer

class _Sio:
    """Connects only to the addresses in `up`."""

    def __init__(self, client, up):
        self.client, self.up, self.tried = client, set(up), []

    def connect(self, url, **kwargs):
        self.tried.append(url)
        if url not in self.up:
            raise ytm_client.socketio.exceptions.ConnectionError("refused")
        self.client.is_connected = True
        self.client._connection_event.set()


def _client(up, name="desk", auto=True):
    c = ytm_client.YTMClient.__new__(ytm_client.YTMClient)
    c._log = mock.Mock()
    c._consecutive_failures = 0
    c._next_retry_at = 0.0
    c._warned_missing_token = False
    c.base_url, c.ytm_token = CONFIGURED, PLACEHOLDER
    c.companion_name, c.auto_discover = name, auto
    c.is_connected = False
    c._connection_event = threading.Event()
    c._config_stamp = c._config_files_stamp()
    c.sio = _Sio(c, up)
    return c


def _found(url=MOVED, addresses=("10.0.0.9",)):
    return mock.patch.object(
        ytm_discovery, "discover",
        return_value=[ytm_discovery.Companion("desk", list(addresses), url)])


def _reason(client):
    return str(client._log.warning.call_args)


def test_follows_the_computer_each_time_it_moves():
    c = _client(up=[MOVED])
    with _found() as discover:
        assert c.connect_client(timeout=1)
        assert discover.call_args.args == ("desk",)
    c.is_connected, c.sio.up = False, {"http://10.0.0.11:9863"}
    with _found("http://10.0.0.11:9863", ["10.0.0.11"]):
        assert c.connect_client(timeout=1)
    # Neither the configured address nor the remembered one: another device may
    # have been given either since.
    assert c.sio.tried == [MOVED, "http://10.0.0.11:9863"]


def test_no_address_is_trusted_while_the_computer_is_away():
    c = _client(up=[CONFIGURED, MOVED])
    with mock.patch.object(ytm_discovery, "discover", return_value=[]):
        assert not c.connect_client(timeout=1)
    assert c.sio.tried == []
    assert c._consecutive_failures == 1
    assert "'desk' was not found" in _reason(c)


def test_the_configured_address_is_preferred_when_it_is_the_same_computer():
    c = _client(up=[CONFIGURED])
    with _found("http://10.99.0.2:9863", ["10.99.0.2", "10.0.0.5"]):
        assert c.connect_client(timeout=1)
    assert c.sio.tried == [CONFIGURED]


def test_a_computer_that_cannot_be_reached_is_one_explained_failure():
    c = _client(up=[])
    with _found(None):
        assert not c.connect_client(timeout=1)
    assert c.sio.tried == [] and c._consecutive_failures == 1
    assert "none of its addresses" in _reason(c)


@pytest.mark.parametrize("kwargs, available", [
    ({"name": None}, True), ({"auto": False}, True), ({}, False)])
def test_without_a_name_or_discovery_only_the_configured_address_is_used(kwargs, available):
    c = _client(up=[MOVED], **kwargs)
    with _found() as discover, mock.patch.object(ytm_discovery, "available", lambda: available):
        assert not c.connect_client(timeout=1)
    discover.assert_not_called()
    assert c.sio.tried == [CONFIGURED]


def test_a_token_from_another_computer_is_not_sent_to_the_configured_one():
    c = _client(up=[CONFIGURED], auto=False)
    c._not_issuer_url = CONFIGURED
    assert not c.connect_client(timeout=1)
    assert c.sio.tried == [] and "for another computer" in _reason(c)
    # The user pointing the setting somewhere else is a decision to try it.
    c._next_retry_at, c.base_url = 0, "http://10.0.0.7:9863/"
    assert not c.connect_client(timeout=1)
    assert c.sio.tried == ["http://10.0.0.7:9863/"]


def test_a_refused_token_is_not_reported_as_unreachable():
    """Needs a different fix from the user than an app that is not running."""
    c = _client(up=[])

    def connect(url, **kwargs):
        c._refused = url == MOVED
        raise ytm_client.socketio.exceptions.ConnectionError("no")

    c.sio.connect = connect
    with _found():
        assert not c.connect_client(timeout=1)
    (message, *args), _ = c._log.warning.call_args
    assert "refused this display's saved token" in message and args == [MOVED]


def test_an_https_address_never_falls_back_to_plain_http():
    c = _client(up=[MOVED])
    c.base_url = "https://ytm.example"
    with _found() as discover:
        assert not c.connect_client(timeout=1)
    discover.assert_not_called()
    assert c.sio.tried == ["https://ytm.example"]


# ---- authentication

@pytest.fixture
def auth(tmp_path, monkeypatch):
    monkeypatch.setattr(authenticate_ytm, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(authenticate_ytm, "CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.setattr(authenticate_ytm, "YTM_AUTH_CONFIG_PATH", str(tmp_path / "ytm_auth.json"))
    replies = {}

    def post(url, json, timeout):
        base, path = url.split("/api/v1/auth/")
        reply = replies.get((base, path))
        if reply is None:
            raise authenticate_ytm.requests.exceptions.ConnectionError("refused")
        status, body = reply
        return SimpleNamespace(ok=status < 400, status_code=status, json=lambda: body)

    monkeypatch.setattr(authenticate_ytm.requests, "post", post)
    return SimpleNamespace(replies=replies, file=tmp_path / "ytm_auth.json")


def _run(capsys):
    code = authenticate_ytm.main()
    return code, json.loads(capsys.readouterr().out)


def test_a_found_computer_is_used_and_its_name_saved(auth, capsys):
    auth.replies[(MOVED, "requestcode")] = (200, {"code": "1234"})
    auth.replies[(MOVED, "request")] = (200, {"token": PLACEHOLDER})
    with _found():
        code, out = _run(capsys)
    assert (code, out["status"]) == (0, "success")
    saved = json.loads(auth.file.read_text())
    assert saved["YTM_COMPANION_TOKEN"] == PLACEHOLDER
    assert saved["YTM_COMPANION_NAME"] == "desk"
    assert saved["YTM_APP_ID_SUFFIX"]
    assert saved["YTM_NOT_ISSUER_URL"] == authenticate_ytm.load_ytm_companion_url()


def test_the_configured_computer_leaves_no_other_address_saved(auth, capsys):
    configured = authenticate_ytm.load_ytm_companion_url()
    auth.file.write_text(json.dumps({"YTM_NOT_ISSUER_URL": configured}))
    auth.replies[(configured, "requestcode")] = (200, {"code": "1234"})
    auth.replies[(configured, "request")] = (200, {"token": PLACEHOLDER})
    with mock.patch.object(ytm_discovery, "discover", return_value=[]):
        code, out = _run(capsys)
    assert code == 0 and "not found by name" in out["message"]
    assert "YTM_NOT_ISSUER_URL" not in json.loads(auth.file.read_text())


def test_a_denied_request_is_reported_as_a_failure(auth, capsys):
    """It used to exit 0, which the web UI shows as success."""
    auth.replies[(MOVED, "requestcode")] = (200, {"code": "1234"})
    auth.replies[(MOVED, "request")] = (403, {"code": "AUTHORIZATION_DENIED"})
    with _found():
        code, out = _run(capsys)
    assert (code, out["status"]) == (1, "error")
    assert "denied" in out["message"]


def test_authorization_turned_off_outranks_an_unreachable_address(auth, capsys):
    auth.replies[(MOVED, "requestcode")] = (403, {"code": "AUTHORIZATION_DISABLED"})
    with _found():
        code, out = _run(capsys)
    assert code == 1
    assert "turn on companion authorization" in out["message"]


def test_another_address_of_the_same_computer_is_not_blocked(auth, capsys):
    auth.replies[(MOVED, "requestcode")] = (200, {"code": "1234"})
    auth.replies[(MOVED, "request")] = (200, {"token": PLACEHOLDER})
    with _found(addresses=["10.0.0.9", "10.0.0.5"]), \
            mock.patch.object(authenticate_ytm, "load_ytm_companion_url", lambda: CONFIGURED):
        assert _run(capsys)[0] == 0
    saved = json.loads(auth.file.read_text())
    assert saved["YTM_COMPANION_NAME"] == "desk" and "YTM_NOT_ISSUER_URL" not in saved


def test_an_https_setup_is_not_authenticated_over_plain_http(auth, capsys):
    auth.replies[(MOVED, "requestcode")] = (200, {"code": "1234"})
    auth.replies[(MOVED, "request")] = (200, {"token": PLACEHOLDER})
    with _found(), mock.patch.object(authenticate_ytm, "load_ytm_companion_url",
                                     lambda: "https://ytm.example"):
        code, out = _run(capsys)
    assert code == 1 and "https://ytm.example" in out["message"]


def test_a_name_from_a_previous_computer_is_dropped(auth):
    auth.file.write_text(json.dumps({"YTM_COMPANION_NAME": "old"}))
    assert authenticate_ytm.save_ytm_token(PLACEHOLDER)
    assert "YTM_COMPANION_NAME" not in json.loads(auth.file.read_text())


def test_a_configured_address_is_matched_to_its_name():
    companions = [ytm_discovery.Companion("desk", ["10.99.0.2", "10.0.0.5"],
                                          "http://10.99.0.2:9863")]
    assert authenticate_ytm._companion_name(CONFIGURED, companions) == "desk"
    assert authenticate_ytm._companion_name(MOVED, companions) is None


# ---- inline album art

def _plugin():
    manager = pytest.importorskip("manager", reason="needs the LEDMatrix core")
    p = manager.MusicPlugin.__new__(manager.MusicPlugin)
    p.logger = mock.Mock()
    p._album_art_lock = threading.Lock()
    return manager, p


def _state(url):
    return {"player": {"trackState": 1, "videoProgress": 1.0},
            "video": {"title": "T", "author": "A", "durationSeconds": 60,
                      "thumbnails": [{"url": url, "width": 60, "height": 60}]}}


def test_inline_art_is_used_without_a_download():
    manager, p = _plugin()
    raw = b"not really a jpeg"
    url = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    with mock.patch.object(manager.requests, "get", side_effect=AssertionError):
        key = p.get_simplified_track_info(_state(url), manager.MusicSource.YTM)["album_art_url"]
        assert key.startswith(manager.INLINE_ART_PREFIX) and len(key) < 40
        assert p._fetch_album_art_bytes(key) == raw
        assert p._fetch_album_art_bytes(manager.INLINE_ART_PREFIX + "gone") is None
    for n in range(3):  # the other thread moving on must not drop this cover
        p._inline_art_key("data:image/png;base64," + base64.b64encode(b"%d" % n).decode())
    assert p._fetch_album_art_bytes(key) == raw
    p._inline_art_key("data:image/png;base64," + base64.b64encode(b"last").decode())
    assert len(p._inline_art) == 4 and p._fetch_album_art_bytes(key) is None
    # Seen again after it was dropped: restored, not only named.
    p._inline_art_source = (url, key)
    again = p.get_simplified_track_info(_state(url), manager.MusicSource.YTM)
    assert again["album_art_url"] == key and p._fetch_album_art_bytes(key) == raw


@pytest.mark.parametrize("url", ["data:", "data:image/svg+xml,<svg/>", "data:image/png;base64,%%%"])
def test_unreadable_inline_art_leaves_the_track_showing(url):
    manager, p = _plugin()
    info = p.get_simplified_track_info(_state(url), manager.MusicSource.YTM)
    assert info["title"] == "T" and info["album_art_url"] is None


def test_nothing_loaded_is_nothing_playing():
    manager, p = _plugin()
    info = p.get_simplified_track_info({"player": None, "video": None}, manager.MusicSource.YTM)
    assert info["title"] == "Nothing Playing"
