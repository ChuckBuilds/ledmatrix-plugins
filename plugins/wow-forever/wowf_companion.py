"""The companion feed: what the in-game addon saw, pushed from the gaming PC.

The LEDForeverSync addon saves each character's XP, rested XP, gold, mail,
honor and more into its SavedVariables on logout. It reaches the Pi one of
three ways:

* ``app`` -- the LEDForeverSync desktop app posts the raw SavedVariables to
  this plugin's own small server after pairing (see :mod:`wowf_receiver`);
  the easy way, with nothing to set up on the Pi;

and, from the ``companion/wowf_sync.py`` agent, as JSON:

* ``mqtt`` -- published retained to a topic (default
  ``ledmatrix/wow-forever/state``); this module subscribes in a background
  thread, so the newest state arrives the moment the agent publishes and
  is there again right after a restart;
* ``file`` -- copied to a path on the Pi (``scp``/``rsync`` from the agent);
  ``poll()`` rereads it when its modification time changes.

The last good state is kept in the plugin cache, so the screens survive a
restart or a broker outage. Payloads are validated and size-capped: the
topic may be writable by other devices on the network.
"""

import json
import logging
import os
import threading
import time
from typing import Any, Dict, Optional

import wowf_model as model
from wowf_receiver import DEFAULT_PORT, Receiver

try:
    import paho.mqtt.client as mqtt
except ImportError:  # the file transport and the API still work without it
    mqtt = None

MAX_PAYLOAD = 512 * 1024
MAX_CHARACTERS = 50
DEFAULT_TOPIC = "ledmatrix/wow-forever/state"


def parse_payload(raw: Any) -> Optional[Dict[str, Any]]:
    """Sync-agent JSON -> ``{"generated_at", "characters": {key: fields}, "account"}``, or None."""
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) > MAX_PAYLOAD:
            return None
        raw = raw.decode("utf-8", "replace")
    if isinstance(raw, str):
        if len(raw) > MAX_PAYLOAD:
            return None
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(raw, dict):
        return None
    chars = raw.get("characters")
    if not isinstance(chars, list):
        return None
    out: Dict[str, Dict[str, Any]] = {}
    for entry in chars[:MAX_CHARACTERS]:
        fields = model.normalize_companion(entry)
        key = model.char_key(fields.get("name"), fields.get("surname"))
        if key:
            out[key] = fields
    generated = model._num(raw.get("generated_at"), None) or time.time()
    account = raw.get("account") if isinstance(raw.get("account"), dict) else {}
    return {"generated_at": float(generated), "characters": out,
            "account": {k: v for k, v in account.items() if isinstance(v, (int, float, str))}}


class CompanionFeed:
    """Receives the sync agent's state over MQTT or from a file, and keeps the newest."""

    def __init__(self, cache_manager, logger: Optional[logging.Logger], plugin_id: str):
        """Restore the last good state from the cache; no transport runs until :meth:`configure`."""
        self.cache = cache_manager
        self.logger = logger or logging.getLogger(__name__)
        self.cache_key = f"{plugin_id}:companion"
        self.plugin_id = plugin_id
        self._lock = threading.Lock()
        self._state: Optional[Dict[str, Any]] = None
        self._dirty = False
        self._client = None
        self._file_mtime: Optional[float] = None
        self.transport = "off"
        self.settings: Dict[str, Any] = {}
        self.connected = False
        self.receiver = Receiver(cache_manager, self.logger, plugin_id, self._accept)
        self._restore()

    # ------------------------------------------------------------------
    # state
    # ------------------------------------------------------------------

    def _restore(self) -> None:
        """Load the last good companion state from the cache (screens survive a restart)."""
        try:
            entry = self.cache.get(self.cache_key, max_age=None)
        except TypeError:
            entry = self.cache.get(self.cache_key)
        except Exception:  # noqa: BLE001 - a corrupt entry is a miss
            entry = None
        data = entry.get("data") if isinstance(entry, dict) else None
        if isinstance(data, dict) and isinstance(data.get("characters"), dict):
            self._state = data

    def _accept(self, raw: Any, source: str) -> bool:
        """Validate a payload and keep it if it's newer than what we have. True if kept.

        Called from the receiver thread, the MQTT thread or :meth:`poll`, hence
        the lock. An older copy (a retained MQTT message arriving late) is dropped.
        """
        state = parse_payload(raw)
        if state is None:
            self.logger.warning("Ignored a malformed companion payload from %s", source)
            return False
        with self._lock:
            current = self._state
            if current and state["generated_at"] < float(current.get("generated_at") or 0):
                return False  # an older retained copy arriving late
            state["received_at"] = time.time()
            self._state = state
            self._dirty = True
        self.logger.info("Companion data: %d character(s) from %s", len(state["characters"]), source)
        return True

    def state(self) -> Optional[Dict[str, Any]]:
        """The newest accepted state, or None."""
        with self._lock:
            return self._state

    def poll(self) -> bool:
        """Called from update(): reread the file, persist new state. True when it changed."""
        if self.transport == "file":
            self._poll_file()
        with self._lock:
            dirty, self._dirty = self._dirty, False
            state = self._state
        if dirty and state is not None:
            try:
                self.cache.set(self.cache_key, {"fetched_at": time.time(), "data": state})
            except Exception as exc:  # noqa: BLE001 - not fatal
                self.logger.debug("Could not cache companion state: %s", exc)
        return dirty

    def _poll_file(self) -> None:
        """Reread the ``file`` transport's JSON when its modification time changes."""
        path = os.path.expanduser(str(self.settings.get("file_path") or ""))
        if not path:
            return
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return
        if mtime == self._file_mtime:
            return
        try:
            if os.path.getsize(path) > MAX_PAYLOAD:
                self.logger.warning("Companion file %s is too large; ignored", path)
                self._file_mtime = mtime
                return
            with open(path, "rb") as fh:
                raw = fh.read(MAX_PAYLOAD + 1)
        except OSError as exc:
            self.logger.warning("Could not read companion file %s: %s", path, exc)
            return
        self._file_mtime = mtime
        self._accept(raw, path)

    # ------------------------------------------------------------------
    # MQTT
    # ------------------------------------------------------------------

    def configure(self, transport: str, settings: Dict[str, Any]) -> None:
        """Apply settings; (re)start the MQTT subscriber when they changed."""
        transport = transport if transport in ("app", "mqtt", "file", "off") else "off"
        if transport == self.transport and settings == self.settings:
            return
        self.stop()
        self.transport, self.settings = transport, dict(settings)
        self._file_mtime = None
        if transport == "mqtt":
            self._start_mqtt()
        elif transport == "app":
            self.connected = self.receiver.start(int(self.settings.get("listen_port", DEFAULT_PORT)))

    def _start_mqtt(self) -> None:
        """Start paho's background client: subscribe to the topic, reconnect with backoff."""
        host = str(self.settings.get("mqtt_host") or "")
        if not host:
            self.logger.warning("Companion transport is MQTT but no broker host is set")
            return
        if mqtt is None:
            self.logger.error("paho-mqtt is not installed; the companion feed is off")
            return
        client_id = f"ledmatrix-{self.plugin_id}-{os.getpid()}"
        try:
            try:
                client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
                                     client_id=client_id, clean_session=True)
            except (TypeError, AttributeError):  # paho 1.x
                client = mqtt.Client(client_id=client_id, clean_session=True)
            if self.settings.get("mqtt_username"):
                client.username_pw_set(str(self.settings["mqtt_username"]),
                                       str(self.settings.get("mqtt_password") or "") or None)
            if self.settings.get("mqtt_tls"):
                client.tls_set()
            client.on_connect = self._on_connect
            client.on_disconnect = self._on_disconnect
            client.on_message = self._on_message
            client.reconnect_delay_set(min_delay=2, max_delay=120)
            # connect_async + loop_start: paho's own thread dials, and keeps
            # redialling with backoff, so a broker that is down at boot is fine.
            client.connect_async(host, int(self.settings.get("mqtt_port") or 1883), keepalive=60)
            client.loop_start()
            self._client = client
        except Exception as exc:  # noqa: BLE001 - bad host, TLS setup...
            self.logger.error("Could not start the companion MQTT client: %s", exc)
            self._client = None

    def _topic(self) -> str:
        """The MQTT topic to subscribe to."""
        return str(self.settings.get("mqtt_topic") or DEFAULT_TOPIC)

    def _on_connect(self, client, userdata, flags, rc, *args) -> None:
        """paho callback: subscribe once the broker accepts us."""
        if rc == 0:
            self.connected = True
            client.subscribe(self._topic(), qos=1)
            self.logger.info("Companion MQTT connected; listening on %s", self._topic())
        else:
            self.connected = False
            self.logger.warning("Companion MQTT refused the connection (rc=%s)", rc)

    def _on_disconnect(self, client, userdata, rc, *args) -> None:
        """paho callback: note the outage (paho reconnects by itself)."""
        self.connected = False
        if rc:
            self.logger.info("Companion MQTT disconnected (rc=%s); paho will reconnect", rc)

    def _on_message(self, client, userdata, msg) -> None:
        """paho callback: hand the payload to :meth:`_accept` without letting an error kill paho's thread."""
        try:
            self._accept(msg.payload, f"mqtt:{msg.topic}")
        except Exception as exc:  # noqa: BLE001 - never kill paho's thread
            self.logger.error("Companion message failed: %s", exc, exc_info=True)

    def stop(self) -> None:
        """Stop the receiver and the MQTT client. Safe to call twice."""
        self.receiver.stop()
        client, self._client = self._client, None
        self.connected = False
        if client is None:
            return
        try:
            client.loop_stop()
        except Exception as exc:  # noqa: BLE001
            self.logger.debug("MQTT loop_stop failed: %s", exc)
        try:
            client.disconnect()
        except Exception as exc:  # noqa: BLE001
            self.logger.debug("MQTT disconnect failed: %s", exc)
