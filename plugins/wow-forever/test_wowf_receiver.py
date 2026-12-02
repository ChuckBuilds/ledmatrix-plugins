"""The LEDForeverSync app transport: the SavedVariables reader, pairing and the HTTP receiver."""

import gzip
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pytest  # noqa: E402

import wowf_companion as comp  # noqa: E402
import wowf_receiver as rx  # noqa: E402
import wowf_savedvars as sv  # noqa: E402

ADDON_LUA = """
LEDForeverSyncDB = {
["characters"] = {
["Zuli Moonfang"] = {
["name"] = "Zuli", ["surname"] = "Moonfang", ["level"] = 36, ["class"] = "mage",
["xp"] = 52097, ["xp_max"] = 71600, ["rested"] = 190, ["resting"] = false, ["money"] = 104173,
["ilvl"] = 0, -- an older build's placeholder
["reps"] = { { ["name"] = "Orgrimmar", ["standing"] = 5, ["value"] = 7725, ["max"] = 12000 } },
["professions"] = {},
["worn"] = { { ["slot"] = "Chest", ["item_id"] = 6097, ["name"] = "Robe", ["cur"] = 20, ["max"] = 80,
               ["quality"] = "uncommon", ["icon"] = 132655 }, { ["slot"] = "bad" } },
},
["Brannoc"] = { ["name"] = "Brannoc", ["level"] = 12, ["class"] = "rogue" },
},
["version"] = 1,
}
"""

TSM_LUA = """
TradeSkillMasterDB = {
["s@Brannoc Ashwood - Horde - PvP@internalData@money"] = 80629,
["s@Brannoc Ashwood - Horde - PvP@internalData@classKey"] = "ROGUE",
}
"""


class Cache:
    def __init__(self):
        self.data = {}

    def get(self, key, max_age=300):
        return self.data.get(key)

    def set(self, key, value, ttl=None):
        self.data[key] = value


# ----------------------------------------------------------------------
# the reader
# ----------------------------------------------------------------------

def test_reader_reads_tables_and_never_executes():
    data = sv.read_text('X = { 1, 2, ["a"] = "q\\"uote", b = true, [3] = nil }\nY = -1.5e2')
    assert data["X"]["a"] == 'q"uote' and data["X"]["b"] is True
    assert data["Y"] == -150.0
    for bad in ('os.execute("rm")', "X = function() end", "X = {", "X = 1 + 2", "return {}"):
        with pytest.raises(ValueError):
            sv.read_text(bad)


def test_reader_refuses_deep_nesting():
    with pytest.raises(ValueError):
        sv.read_text("X = " + "{" * (sv.MAX_DEPTH + 5) + "}" * (sv.MAX_DEPTH + 5))


def test_build_state_merges_addon_over_tsm_and_adopts_surnames():
    state = sv.build_state([(sv.ADDON_FILE, ADDON_LUA, 200.0), (sv.TSM_FILE, TSM_LUA, 100.0)])
    assert state["generated_at"] == 200.0
    chars = {f"{c['name']} {c['surname']}": c for c in state["characters"]}
    assert set(chars) == {"Zuli Moonfang", "Brannoc Ashwood"}
    zuli = chars["Zuli Moonfang"]
    assert (zuli["xp"], zuli["xp_max"], zuli["money"]) == (52097, 71600, 104173)
    assert "ilvl" not in zuli and "professions" not in zuli  # placeholders dropped
    assert zuli["worn"] == [{"slot": "Chest", "name": "Robe", "cur": 20, "max": 80, "quality": "uncommon",
                             "item_id": 6097, "icon": 132655}]  # the malformed entry is dropped
    brannoc = chars["Brannoc Ashwood"]  # surname-less addon record joined TSM's
    assert brannoc["level"] == 12 and brannoc["money"] == 80629


def test_build_state_skips_a_broken_file():
    state = sv.build_state([(sv.ADDON_FILE, "garbage {", 1.0), (sv.TSM_FILE, TSM_LUA, 2.0)])
    assert [c["name"] for c in state["characters"]] == ["Brannoc"]


# ----------------------------------------------------------------------
# pairing
# ----------------------------------------------------------------------

def _receiver(cache=None):
    got = []
    r = rx.Receiver(cache or Cache(), None, "wow-forever", lambda state, source: got.append(state) or True)
    return r, got


def test_pairing_hands_out_a_token_once_and_keeps_only_its_hash():
    cache = Cache()
    r, _ = _receiver(cache)
    code = r.code
    out = r.pair(code, "Gaming PC")
    assert out and out["token"].startswith(rx.TOKEN_PREFIX)
    assert r.code != code  # one pairing per code
    stored = json.dumps(cache.data)
    assert out["token"] not in stored and rx._digest(out["token"]) in stored
    assert r.device_for(f"Bearer {out['token']}")["name"] == "Gaming PC"
    assert r.device_for("Bearer nope") is None and r.device_for(None) is None
    # a restart remembers the device
    again, _ = _receiver(cache)
    assert again.paired and again.device_for(f"Bearer {out['token']}")


def test_wrong_codes_rotate_the_code_and_pause_pairing():
    r, _ = _receiver()
    first = r.code
    wrong = "000000" if first != "000000" else "111111"
    for _ in range(rx.MAX_WRONG_CODES):
        assert r.pair(wrong, "x") is None
    assert r.code != first
    assert r.pairing_info()["code"] is None  # the panel says "wait a minute"
    with pytest.raises(PermissionError):
        r.pair(r.code, "x")


def test_show_code_requests_are_timed_and_end_on_pairing():
    r, _ = _receiver()
    assert not r.code_requested()
    v = r.version
    assert r.request_code() == rx.SHOW_CODE_SECONDS
    assert r.code_requested() and r.version == v + 1
    assert r.request_code() <= rx.SHOW_CODE_SECONDS  # a quick repeat changes nothing
    assert r.version == v + 1
    r.pair(r.code, "pc")
    assert not r.code_requested()


def test_code_accepts_spaces_and_dashes():
    r, _ = _receiver()
    code = r.code
    assert r.pair(f"{code[:3]} {code[3:]}", "pc") is not None


# ----------------------------------------------------------------------
# the HTTP server
# ----------------------------------------------------------------------

def _call(port, method, path, body=None, token=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}/wowf/v1/{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # nosec B310 - local test server
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


@pytest.fixture
def server():
    r, got = _receiver()
    assert r.start(0)
    yield r, got
    r.stop()


def test_hello_pair_sync_status_unpair(server):
    r, got = server
    status, shown = _call(r.port, "POST", "show-code", {})
    assert status == 200 and shown["seconds"] > 0 and r.code_requested()
    status, hello = _call(r.port, "GET", "hello")
    assert status == 200 and hello["service"] == "wow-forever" and hello["paired"] is False
    assert hello["id"] == r.install_id and len(r.install_id) == 16
    assert _call(r.port, "POST", "pair", {"code": "nope", "device": "pc"})[0] == 403
    status, paired = _call(r.port, "POST", "pair", {"code": r.code, "device": "Gaming PC"})
    assert status == 200
    token = paired["token"]
    files = [{"name": sv.ADDON_FILE, "text": ADDON_LUA, "mtime": 1795999728},
             {"name": "Evil.lua", "text": "X = 1"}]  # anything but our two files is ignored
    assert _call(r.port, "POST", "sync", {"files": files})[0] == 401
    status, result = _call(r.port, "POST", "sync", {"files": files}, token)
    assert status == 200 and result["ok"] and "Zuli Moonfang" in result["characters"]
    assert got and got[-1]["generated_at"] == 1795999728
    status, st = _call(r.port, "GET", "status", token=token)
    assert status == 200 and st["last_sync"]["device"] == "Gaming PC"
    assert _call(r.port, "POST", "unpair", {}, token)[0] == 200
    assert _call(r.port, "GET", "status", token=token)[0] == 401


def test_gzip_bodies_are_accepted(server):
    r, got = server
    token = r.pair(r.code, "pc")["token"]
    raw = gzip.compress(json.dumps({"files": [{"name": sv.TSM_FILE, "text": TSM_LUA}]}).encode())
    status, result = _call(r.port, "POST", "sync", token=token, raw=raw, headers={"Content-Encoding": "gzip"})
    assert status == 200 and result["characters"] == ["Brannoc Ashwood"]


def test_browsers_bad_bodies_and_big_requests_are_refused(server):
    r, _ = server
    token = r.pair(r.code, "pc")["token"]
    assert _call(r.port, "GET", "hello", headers={"Origin": "https://evil.example"})[0] == 403
    assert _call(r.port, "POST", "sync", token=token, raw=b"not json")[0] == 400
    assert _call(r.port, "POST", "sync", {"files": []}, token)[0] == 400
    assert _call(r.port, "POST", "sync", {"files": [{"name": "Other.lua", "text": "X=1"}]}, token)[0] == 400
    bomb = gzip.compress(b" " * (rx.MAX_DECODED + 1024))
    assert _call(r.port, "POST", "sync", token=token, raw=bomb, headers={"Content-Encoding": "gzip"})[0] == 413
    assert _call(r.port, "GET", "nowhere")[0] == 404


def test_companion_feed_app_transport_feeds_state(tmp_path):
    feed = comp.CompanionFeed(Cache(), None, "wow-forever")
    feed.configure("app", {"listen_port": 0})
    try:
        r = feed.receiver
        assert r.running and feed.connected
        token = r.pair(r.code, "pc")["token"]
        status, _ = _call(r.port, "POST", "sync", {"files": [{"name": sv.ADDON_FILE, "text": ADDON_LUA}]}, token)
        assert status == 200
        assert feed.poll() is True
        assert "zuli-moonfang" in feed.state()["characters"]
    finally:
        feed.stop()
    assert not feed.receiver.running


# ----------------------------------------------------------------------
# hardening (see the threat model in wowf_receiver's docstring)
# ----------------------------------------------------------------------

def test_codes_are_refused_while_not_on_the_panel():
    r, _ = _receiver()
    r.pair(r.code, "first pc")
    assert not r.pairing_open()  # paired, nothing asked: the panel shows no code
    with pytest.raises(LookupError):
        r.pair(r.code, "someone else")
    r.request_code()  # the app's "Show code on the panel"
    assert r.pairing_open() and r.pair(r.code, "second pc")
    r.keep_code_visible = True  # the "Always show the pairing code" setting
    assert r.pairing_open()


def test_each_lockout_is_twice_as_long_and_success_resets_it(monkeypatch):
    r, _ = _receiver()
    clock = [1000.0]
    monkeypatch.setattr(rx.time, "time", lambda: clock[0])
    pauses = []
    for _ in range(3):
        for _ in range(rx.MAX_WRONG_CODES):
            r.pair("x", "pc")
        pauses.append(r._locked_until - clock[0])
        clock[0] = r._locked_until
    assert pauses == [rx.LOCKOUT_SECONDS, 2 * rx.LOCKOUT_SECONDS, 4 * rx.LOCKOUT_SECONDS]
    for _ in range(20):
        for _ in range(rx.MAX_WRONG_CODES):
            r.pair("x", "pc")
        clock[0] = r._locked_until
    assert r._locked_until - clock[0] <= rx.MAX_LOCKOUT_SECONDS
    r.pair(r.code, "pc")
    assert r._lockouts == 0


def test_device_names_are_cleaned():
    r, _ = _receiver()
    r.pair(r.code, "evil\npc\x1b[31m" + "x" * 100)
    name = r.devices[0]["name"]
    assert "\n" not in name and "\x1b" not in name and len(name) == 40
    assert rx._clean_name("") == "PC"


def test_requests_without_a_token_are_small(server):
    r, _ = server
    big = {"code": "1" * (rx.MAX_OPEN_BODY + 10), "device": "pc"}
    assert _call(r.port, "POST", "pair", big)[0] == 413
    assert _call(r.port, "POST", "show-code", big)[0] == 413


def test_pairing_over_http_needs_the_code_on_the_panel(server):
    r, _ = server
    assert _call(r.port, "POST", "pair", {"code": r.code, "device": "pc"})[0] == 200
    status, body = _call(r.port, "POST", "pair", {"code": r.code, "device": "pc2"})
    assert status == 409 and "no longer on the panel" in body["error"]


def test_connections_beyond_the_limit_are_closed(server):
    import socket as sock_mod
    r, _ = server
    idle = []
    try:
        for _ in range(rx.MAX_CONNECTIONS):
            s = sock_mod.create_connection(("127.0.0.1", r.port), timeout=5)
            idle.append(s)
        import time as t
        t.sleep(0.3)  # let the server pick them up
        extra = sock_mod.create_connection(("127.0.0.1", r.port), timeout=5)
        extra.sendall(b"GET /wowf/v1/hello HTTP/1.0\r\n\r\n")
        assert extra.recv(100) == b""  # closed without an answer
        extra.close()
    finally:
        for s in idle:
            s.close()
    import time as t
    t.sleep(0.3)
    assert _call(r.port, "GET", "hello")[0] == 200  # slots come back


def test_reader_is_fast_on_hostile_text():
    import time as t
    start = t.time()
    for text in ("--[[\n" * 400_000, "X = { " + "[[a, " * 100_000 + "}", 'X = "' + 'a"b' * 300_000):
        with pytest.raises(ValueError):
            sv.read_text(text)
    with pytest.raises(ValueError):
        sv.read_text("X = { [{}] = 1 }")
    assert t.time() - start < 5
    assert sv.read_text('X = "a\\\nb" --[[ note ]] Y = [[raw]]') == {"X": "a\nb", "Y": "raw"}


def test_decimal_escapes_are_linear_and_correct():
    """Each \\ddd escape used to copy the rest of the string: quadratic on a string of escapes."""
    import time as t
    start = t.time()
    assert sv.read_text('X = "' + "\\065" * 300_000 + '"') == {"X": "A" * 300_000}
    assert t.time() - start < 5
    # one, two and three digits; a fourth digit is a plain character; values wrap at 256
    assert sv.read_text('X = "\\9\\65\\0651\\300"') == {"X": "\t" + "A" + "A1" + chr(300 % 256)}


def test_worn_items_survive_the_whole_path_from_the_addon_file(server):
    """Addon file -> receiver -> companion feed -> plugin fields: the icon file number arrives."""
    feed = comp.CompanionFeed(Cache(), None, "wow-forever")
    try:
        feed.receiver.on_state = feed._accept
        assert feed.receiver.accept_files([{"name": sv.ADDON_FILE, "text": ADDON_LUA}], {"name": "pc"})["ok"]
        zuli = feed.state()["characters"]["zuli-moonfang"]
        assert zuli["worn"] == [{"slot": "Chest", "name": "Robe", "cur": 20, "max": 80, "quality": "uncommon",
                                 "item_id": 6097, "icon": 132655}]
    finally:
        feed.stop()


def test_install_id_is_kept_across_restarts():
    cache = Cache()
    first, _ = _receiver(cache)
    again, _ = _receiver(cache)
    assert first.install_id == again.install_id
    other, _ = _receiver(Cache())
    assert other.install_id != first.install_id
