"""The companion feed: payload validation, the file transport, ordering."""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wowf_companion as comp  # noqa: E402

with open(os.path.join(HERE, "test", "fixtures", "raw_payloads.json"), encoding="utf-8") as fh:
    PAYLOAD = json.load(fh)["sync_payload"]


class Cache:
    def __init__(self):
        self.data = {}

    def get(self, key, max_age=300):
        return self.data.get(key)

    def set(self, key, value, ttl=None):
        self.data[key] = value


def test_parse_payload_normalises_and_keys():
    state = comp.parse_payload(json.dumps(PAYLOAD))
    assert set(state["characters"]) == {"thrak-ironhide", "zuli-moonfang", "brannoc-ashwood", "elira-dawnsong"}
    zuli = state["characters"]["zuli-moonfang"]
    assert zuli["class"] == "mage" and zuli["rested"] == 30240 and zuli["resting"] is True
    assert state["account"]["legacy_points"] == 23


def test_parse_payload_rejects_junk():
    assert comp.parse_payload("not json") is None
    assert comp.parse_payload({"characters": "x"}) is None
    assert comp.parse_payload(b"x" * (comp.MAX_PAYLOAD + 1)) is None
    assert comp.parse_payload({"characters": [{"name": ""}, "bad"]})["characters"] == {}


def test_file_transport_reads_on_change_and_caches(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps(PAYLOAD))
    cache = Cache()
    feed = comp.CompanionFeed(cache, None, "wow-forever")
    feed.configure("file", {"file_path": str(path)})
    assert feed.poll() is True
    assert "zuli-moonfang" in feed.state()["characters"]
    assert cache.data["wow-forever:companion"]["data"]["characters"]
    assert feed.poll() is False  # unchanged file
    restored = comp.CompanionFeed(cache, None, "wow-forever")
    assert "thrak-ironhide" in restored.state()["characters"]


def test_older_payload_does_not_replace_newer():
    feed = comp.CompanionFeed(Cache(), None, "wow-forever")
    assert feed._accept(json.dumps(dict(PAYLOAD, generated_at=time.time())), "test")
    assert not feed._accept(json.dumps(dict(PAYLOAD, generated_at=1.0, characters=[])), "test")
    assert feed.state()["characters"]


def test_mqtt_without_host_stays_off():
    feed = comp.CompanionFeed(Cache(), None, "wow-forever")
    feed.configure("mqtt", {"mqtt_host": ""})
    assert feed._client is None
    feed.stop()
