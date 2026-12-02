"""The desktop sync agent's deliveries: a stalled destination fails, it never hangs or crashes."""

import argparse
import os
import subprocess  # nosec B404 - only for subprocess.TimeoutExpired; nothing is run
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
for path in (HERE, os.path.join(HERE, "companion")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wowf_sync as sync  # noqa: E402


def _args(**kw):
    base = dict(mqtt_host="broker", mqtt_port=1883, mqtt_user="", mqtt_password="", topic="t", tls=False)  # nosec B106 - fake credentials for a stand-in client
    base.update(kw)
    return argparse.Namespace(**base)


class _Info:
    def __init__(self, acked):
        self.acked, self.waited = acked, None

    def wait_for_publish(self, timeout=None):
        self.waited = timeout

    def is_published(self):
        return self.acked


def _fake_paho(monkeypatch, acked=True, connect_rc=0, never_connects=False):
    """Install a stand-in paho.mqtt.client that records what the agent did.

    Like the real one, connect_async() only records the target; the network
    thread (loop_start here) does the connecting and reports via on_connect.
    """
    calls = []

    class Client:
        def __init__(self, **kw):
            self.on_connect = None
            calls.append(("init", kw))

        def username_pw_set(self, user, password):
            calls.append(("auth", user, password))

        def tls_set(self):
            calls.append(("tls",))

        def connect_async(self, host, port, keepalive=60):
            calls.append(("connect_async", host, port, keepalive))

        def loop_start(self):
            calls.append(("loop_start",))
            if not never_connects:
                self.on_connect(self, None, {}, connect_rc)

        def loop_stop(self):
            calls.append(("loop_stop",))

        def publish(self, topic, payload, qos=0, retain=False):
            calls.append(("publish", topic, qos, retain))
            self.info = _Info(acked)
            calls.append(("info", self.info))
            return self.info

        def disconnect(self):
            calls.append(("disconnect",))

    client_mod = types.SimpleNamespace(Client=Client)  # no CallbackAPIVersion, like paho 1.x
    paho = types.ModuleType("paho")
    mqtt = types.ModuleType("paho.mqtt")
    mqtt.client = client_mod
    paho.mqtt = mqtt
    monkeypatch.setitem(sys.modules, "paho", paho)
    monkeypatch.setitem(sys.modules, "paho.mqtt", mqtt)
    monkeypatch.setitem(sys.modules, "paho.mqtt.client", client_mod)
    return calls


def test_mqtt_publish_is_retained_qos1_and_waits_for_the_ack(monkeypatch):
    calls = _fake_paho(monkeypatch, acked=True)
    assert sync.publish_mqtt("{}", _args(mqtt_user="u", mqtt_password="p")) is True  # nosec B106 - fake credentials for a stand-in client
    assert ("publish", "t", 1, True) in calls and ("auth", "u", "p") in calls
    assert ("connect_async", "broker", 1883, int(sync.MQTT_DEADLINE)) in calls
    info = next(c[1] for c in calls if c[0] == "info")
    assert 0 < info.waited <= sync.MQTT_DEADLINE  # only the time left of the one deadline
    assert [c[0] for c in calls][-2:] == ["disconnect", "loop_stop"]


def test_mqtt_without_an_ack_in_time_is_a_failure_not_a_hang(monkeypatch):
    calls = _fake_paho(monkeypatch, acked=False)
    assert sync.publish_mqtt("{}", _args()) is False
    assert ("disconnect",) in calls


def test_mqtt_broker_that_never_connects_fails_at_the_deadline(monkeypatch):
    """DNS, TCP and TLS all happen in paho's thread; a stall there is bounded too."""
    import time
    monkeypatch.setattr(sync, "MQTT_DEADLINE", 0.3)
    calls = _fake_paho(monkeypatch, never_connects=True)
    start = time.monotonic()
    assert sync.publish_mqtt("{}", _args()) is False
    assert time.monotonic() - start < 2
    assert not any(c[0] == "publish" for c in calls) and ("disconnect",) in calls


def test_mqtt_refused_connection_is_a_failure(monkeypatch):
    calls = _fake_paho(monkeypatch, connect_rc=5)  # 5 = not authorised
    assert sync.publish_mqtt("{}", _args()) is False
    assert not any(c[0] == "publish" for c in calls)


def test_scp_that_stalls_or_cannot_start_is_a_failed_delivery(monkeypatch):
    monkeypatch.setattr(sync.shutil, "which", lambda name: "/usr/bin/scp")
    for error in (subprocess.TimeoutExpired("scp", 60), OSError("exec failed")):
        def boom(*a, error=error, **kw):
            raise error
        monkeypatch.setattr(sync.subprocess, "run", boom)
        assert sync.copy_scp("{}", "pi@host:/tmp/state.json") is False
