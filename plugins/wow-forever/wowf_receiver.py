"""Receives SavedVariables from the LEDForeverSync desktop app.

The app runs on the gaming PC. Each time WoW writes ``LEDForeverSync.lua``
(on logout or ``/reload``) it posts the raw file here, and this module turns
it into companion state with :mod:`wowf_savedvars`. Nothing to install on the
Pi and no broker: the plugin listens on its own port (default 5771).

Pairing, like a TV app: while the panel shows a six-digit code, the app sends
that code once and gets a long random device token back. Only the token's
SHA-256 is kept (in the plugin cache), every later request must carry it, and
the panel stops showing the code once a PC is paired.

Threat model, so a reviewer can check the choices below against it. The
receiver listens on the home network. Anyone on that network can reach it;
only someone who can *see the panel* should be able to pair. What a paired
device can do is limited: send character data to show on the panel. It can't
read anything back except its own last sync, and nothing it sends is executed.

* A code is accepted only while it is on the panel (see :meth:`Receiver.pairing_open`).
* Five wrong codes in a row replace the code and pause pairing; each further
  pause is twice as long (1 min, 2, 4 ... capped at an hour), so guessing a
  one-in-a-million code by brute force would take years.
* Requests without a token may carry at most :data:`MAX_OPEN_BODY` bytes, and
  at most :data:`MAX_CONNECTIONS` requests are served at once, so a noisy device
  on the network can't exhaust the Pi's memory or threads.

HTTP API (JSON both ways, under ``/wowf/v1``):

* ``GET  /hello`` -- who is listening; no token needed (the app's discovery).
  Includes ``id``, a random id made once per install, so the app can tell
  *its* display from another one with the same hostname.
* ``POST /pair``  -- ``{"code", "device"}`` -> ``{"token", "device_id"}``.
* ``POST /sync``  -- token; ``{"files": [{"name", "text", "mtime"}]}``,
  optionally gzip-encoded -> ``{"ok", "characters": [...]}``.
* ``GET  /status``-- token; last sync and the characters it held.
* ``POST /unpair``-- token; forget this device (the app's "Disconnect").
* ``POST /show-code`` -- no token; put the pairing card on the panel now, for
  :data:`SHOW_CODE_SECONDS` (the app asks while it waits for the code, and on
  its "Show code on the panel" button). It reveals nothing over the network.

Requests from web pages are refused (any ``Origin`` header): the app is not a
browser, and a site the user visits must not be able to reach this port.
The server is also advertised over mDNS as ``_wowforever._tcp`` when the
``zeroconf`` package is installed, so the app finds the Pi by itself.
"""

import gzip
import hashlib
import hmac
import json
import logging
import secrets
import socket
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional

import wowf_savedvars as savedvars

try:  # optional: lets the desktop app find the Pi without typing an address
    from zeroconf import ServiceInfo, Zeroconf
except ImportError:  # pragma: no cover - depends on the install
    ServiceInfo = Zeroconf = None

API_VERSION = 1
DEFAULT_PORT = 5771
SERVICE_TYPE = "_wowforever._tcp.local."
MAX_BODY = 4 * 1024 * 1024          # bytes on the wire, for a paired device's sync
MAX_DECODED = 8 * 1024 * 1024       # after gzip (a SavedVariables file compresses ~10x)
MAX_OPEN_BODY = 4 * 1024            # bytes, for requests without a token (pair, show-code)
#: Per-file caps. A real LEDForeverSync.lua is ~50 KB; TradeSkillMaster.lua can be a few MB.
MAX_FILE = {savedvars.ADDON_FILE: 2 * 1024 * 1024, savedvars.TSM_FILE: 6 * 1024 * 1024}
MAX_FILES = 16                      # one of each file per WoW account folder
MAX_DEVICES = 8                     # paired PCs; the oldest is dropped beyond this
MAX_CONNECTIONS = 8                 # requests handled at once; more are closed straight away
MAX_WRONG_CODES = 5                 # wrong codes in a row before pairing pauses
LOCKOUT_SECONDS = 60.0              # the first pause; doubles each time up to MAX_LOCKOUT_SECONDS
MAX_LOCKOUT_SECONDS = 3600.0
TOKEN_PREFIX = "wowf_"  # nosec B105 - a prefix, not a secret; makes a leaked token recognisable in logs or bug reports
SHOW_CODE_SECONDS = 120.0           # how long a show-code request keeps the code on the panel
SHOW_CODE_MIN_GAP = 3.0             # show-code requests closer together than this are ignored


def _digest(token: str) -> str:
    """What is stored for a device token. A plain SHA-256 is enough here: tokens are
    32 random bytes, so there is nothing to brute-force, unlike a password."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _clean_name(name: Any) -> str:
    """A device name safe for logs and the panel: printable characters only, 40 at most."""
    text = "".join(ch for ch in str(name or "") if ch.isprintable()).strip()
    return text[:40] or "PC"


def local_ip() -> str:
    """This Pi's LAN address (no packet is sent: UDP connect only picks a route)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.254.254.254", 1))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


class Receiver:
    """The listener, the pairing state and the paired-device list."""

    def __init__(self, cache_manager, logger: Optional[logging.Logger], plugin_id: str,
                 on_state: Callable[[Dict[str, Any], str], bool]):
        """``on_state(state, source)`` receives each parsed sync; it returns True if the state was kept.

        A fresh pairing code is drawn on every start, so a code seen before a
        restart is useless afterwards.
        """
        self.cache = cache_manager
        self.logger = logger or logging.getLogger(__name__)
        self.devices_key = f"{plugin_id}:devices"
        self.install_id = self._load_install_id(f"{plugin_id}:install_id")
        self.on_state = on_state
        self.port = DEFAULT_PORT
        self.version = 0  # bumped whenever what the panel should show changes
        self.last_sync: Optional[Dict[str, Any]] = None
        self._lock = threading.Lock()
        self._parse_lock = threading.Lock()
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._zeroconf = None
        self._wrong = 0               # wrong codes in a row
        self._lockouts = 0            # pauses so far; each doubles the next one
        self._locked_until = 0.0
        #: Set by the plugin from its "Always show the pairing code" setting.
        self.keep_code_visible = False
        self.show_code_until = 0.0
        self._show_code_at = 0.0
        self.code = self._new_code()
        self.devices: List[Dict[str, Any]] = self._load_devices()
        self.error: Optional[str] = None

    # ------------------------------------------------------------------
    # devices and pairing
    # ------------------------------------------------------------------

    @staticmethod
    def _new_code() -> str:
        """Six random digits from the OS's secure random source."""
        return f"{secrets.randbelow(1_000_000):06d}"

    def _load_install_id(self, key: str) -> str:
        """This display's random id, made on first start and kept in the cache. Not a secret."""
        try:
            entry = self.cache.get(key, max_age=None)
        except TypeError:
            entry = self.cache.get(key)
        except Exception:  # noqa: BLE001 - a corrupt entry gets a new id
            entry = None
        data = entry.get("data") if isinstance(entry, dict) else None
        if isinstance(data, str) and data:
            return data
        new = secrets.token_hex(8)
        try:
            self.cache.set(key, {"fetched_at": time.time(), "data": new})
        except Exception as exc:  # noqa: BLE001 - the id then changes on restart; pairing still works
            self.logger.debug("Could not save the install id: %s", exc)
        return new

    def _load_devices(self) -> List[Dict[str, Any]]:
        """Paired devices from the plugin cache. Only token hashes are stored, never tokens."""
        try:
            entry = self.cache.get(self.devices_key, max_age=None)
        except TypeError:
            entry = self.cache.get(self.devices_key)
        except Exception:  # noqa: BLE001 - a corrupt entry is no devices
            entry = None
        data = entry.get("data") if isinstance(entry, dict) else None
        if not isinstance(data, list):
            return []
        return [d for d in data if isinstance(d, dict) and isinstance(d.get("hash"), str)][:MAX_DEVICES]

    def _save_devices(self) -> None:
        """Persist the paired devices so pairing survives a restart."""
        try:
            self.cache.set(self.devices_key, {"fetched_at": time.time(), "data": self.devices})
        except Exception as exc:  # noqa: BLE001 - pairing still works until a restart
            self.logger.warning("Could not save paired devices: %s", exc)

    @property
    def paired(self) -> bool:
        """At least one PC is paired."""
        return bool(self.devices)

    def pairing_open(self, now: Optional[float] = None) -> bool:
        """The code is on the panel, so pairing is allowed.

        That is: no PC is paired yet (the panel shows the code until one is),
        the app asked for the code within the last two minutes, or the user
        turned on "Always show the pairing code". The plugin uses this same
        rule to decide when to draw the card, so a code is never accepted
        while nobody can see it.
        """
        return not self.paired or self.keep_code_visible or self.code_requested(now)

    def pairing_info(self) -> Dict[str, Any]:
        """What the panel shows while waiting for a PC."""
        with self._lock:
            locked = time.time() < self._locked_until
            return {"code": None if locked else self.code, "address": f"{local_ip()}:{self.port}",
                    "host": socket.gethostname(), "devices": [d.get("name") for d in self.devices],
                    "error": self.error}

    def code_requested(self, now: Optional[float] = None) -> bool:
        """The app asked for the pairing card to be on the panel right now."""
        return (time.time() if now is None else now) < self.show_code_until

    def request_code(self) -> float:
        """Show the pairing card for a while; returns the seconds it stays up."""
        now = time.time()
        with self._lock:
            if now - self._show_code_at >= SHOW_CODE_MIN_GAP:
                self._show_code_at = now
                if not self.code_requested(now):
                    self.version += 1
                self.show_code_until = now + SHOW_CODE_SECONDS
        return max(0.0, self.show_code_until - now)

    def pair(self, code: str, device: str) -> Optional[Dict[str, Any]]:
        """A new device token for the right code, else None.

        Raises PermissionError while pairing is paused after wrong codes, and
        LookupError while the code isn't on the panel (see :meth:`pairing_open`).
        The token is returned once and never stored: only its hash is kept.
        """
        now = time.time()
        with self._lock:
            if now < self._locked_until:
                raise PermissionError("pairing paused")
            if not self.pairing_open(now):
                raise LookupError("no code on the panel")
            typed = str(code).strip().replace(" ", "").replace("-", "")  # "582 168" and "582-168" both work
            if not hmac.compare_digest(typed, self.code):  # constant time: no timing hints about the code
                self._wrong += 1
                if self._wrong >= MAX_WRONG_CODES:
                    pause = min(MAX_LOCKOUT_SECONDS, LOCKOUT_SECONDS * (2 ** self._lockouts))
                    self._wrong = 0
                    self._lockouts += 1
                    self._locked_until = now + pause
                    self.code = self._new_code()  # whatever was learnt about the old code is useless
                    self.version += 1
                    self.logger.warning("Too many wrong pairing codes; pairing paused for %d s", pause)
                return None
            token = TOKEN_PREFIX + secrets.token_urlsafe(32)
            record = {"id": secrets.token_hex(6), "name": _clean_name(device),
                      "hash": _digest(token), "paired_at": now, "last_seen": now}
            self.devices = (self.devices + [record])[-MAX_DEVICES:]
            self._wrong = 0
            self._lockouts = 0
            self.code = self._new_code()  # a code is good for one pairing
            self.show_code_until = 0.0  # done: back to the normal rotation
            self.version += 1
            self._save_devices()
        self.logger.info("Paired the LEDForeverSync app on %s", record["name"])
        return {"token": token, "device_id": record["id"]}

    def device_for(self, header: Optional[str]) -> Optional[Dict[str, Any]]:
        """The paired device an ``Authorization: Bearer <token>`` header belongs to, or None."""
        if not header or not header.startswith("Bearer "):
            return None
        digest = _digest(header[7:].strip())
        with self._lock:
            for d in self.devices:
                if hmac.compare_digest(d["hash"], digest):
                    return d
        return None

    def unpair(self, device_id: str) -> bool:
        """Forget one device (its token stops working). True if it was paired."""
        with self._lock:
            before = len(self.devices)
            self.devices = [d for d in self.devices if d.get("id") != device_id]
            changed = len(self.devices) != before
            if changed:
                self.version += 1
                self._save_devices()
        return changed

    # ------------------------------------------------------------------
    # sync
    # ------------------------------------------------------------------

    def accept_files(self, files: Any, device: Dict[str, Any]) -> Dict[str, Any]:
        """Parse posted SavedVariables and hand the state on. Raises ValueError for a bad request."""
        if not isinstance(files, list) or not files or len(files) > MAX_FILES:
            raise ValueError("files must be a non-empty list")
        triples = []
        for f in files:
            if not isinstance(f, dict):
                raise ValueError("each file must be an object")
            name, text = f.get("name"), f.get("text")
            if name not in MAX_FILE or not isinstance(text, str):
                continue  # only the two files we read; anything else is ignored
            if len(text) > MAX_FILE[name]:
                self.logger.info("Skipped an oversized %s (%d bytes)", name, len(text))
                continue
            mtime = f.get("mtime")
            mtime = float(mtime) if isinstance(mtime, (int, float)) and 0 < mtime < 4e9 else time.time()
            triples.append((name, text, mtime))
        if not triples:
            raise ValueError(f"no {savedvars.ADDON_FILE} or {savedvars.TSM_FILE} in the request")
        with self._parse_lock:  # one parse at a time: a Pi has little to spare
            state = savedvars.build_state(triples, self.logger)
        state["source"] = "app"
        state["generated_at"] = state["generated_at"] or time.time()
        accepted = self.on_state(state, f"app:{device.get('name')}")
        names = [f"{c.get('name', '')} {c.get('surname', '')}".strip() for c in state["characters"]]
        with self._lock:
            device["last_seen"] = time.time()
            self.last_sync = {"at": device["last_seen"], "device": device.get("name"), "characters": names}
            self._save_devices()
        return {"ok": True, "accepted": bool(accepted), "characters": names}

    # ------------------------------------------------------------------
    # server
    # ------------------------------------------------------------------

    def start(self, port: int) -> bool:
        """Listen on ``port`` (all interfaces: the PC is elsewhere on the LAN). False if it's taken."""
        self.stop()
        self.port = int(port)
        try:
            server = _Server(("", self.port), _handler_for(self))  # nosec B104 - LAN service by design
        except OSError as exc:
            self.error = f"port {self.port} busy"
            self.logger.error("LEDForeverSync receiver could not listen on port %s: %s", self.port, exc)
            return False
        self.port = server.server_address[1]  # the real one when asked for port 0 (tests)
        self._server = server
        self.error = None
        self._thread = threading.Thread(target=server.serve_forever, name="wowf-receiver", daemon=True)
        self._thread.start()
        self.logger.info("LEDForeverSync receiver listening on %s:%s (%s)", local_ip(), self.port,
                         f"{len(self.devices)} paired PC(s)" if self.paired else "pairing code on the panel")
        threading.Thread(target=self._advertise, name="wowf-mdns", daemon=True).start()
        return True

    def _advertise(self) -> None:
        """Announce the receiver over mDNS (``_wowforever._tcp``) so the app finds it without an address."""
        if Zeroconf is None or ServiceInfo is None:
            return
        try:
            host = socket.gethostname()
            info = ServiceInfo(SERVICE_TYPE, f"{host}.{SERVICE_TYPE}", addresses=[socket.inet_aton(local_ip())],
                               port=self.port, properties={"v": str(API_VERSION)}, server=f"{host}.local.")
            zc = Zeroconf()
            zc.register_service(info)
            self._zeroconf = (zc, info)
        except Exception as exc:  # noqa: BLE001 - discovery is a convenience
            self.logger.info("mDNS advertisement unavailable: %s", exc)

    def stop(self) -> None:
        """Stop listening and withdraw the mDNS announcement. Safe to call twice."""
        server, self._server = self._server, None
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception as exc:  # noqa: BLE001
                self.logger.debug("Receiver shutdown failed: %s", exc)
        zc, self._zeroconf = self._zeroconf, None
        if zc is not None:
            try:
                zc[0].unregister_service(zc[1])
                zc[0].close()
            except Exception as exc:  # noqa: BLE001
                self.logger.debug("mDNS shutdown failed: %s", exc)

    @property
    def running(self) -> bool:
        """The server is listening."""
        return self._server is not None


class _Server(ThreadingHTTPServer):
    """A threaded HTTP server that serves at most :data:`MAX_CONNECTIONS` requests at once.

    ``ThreadingHTTPServer`` starts a thread per connection without limit; on a
    Pi, a device opening hundreds of idle connections could exhaust it. Extra
    connections are closed straight away instead.
    """

    daemon_threads = True

    def __init__(self, *args: Any, **kwargs: Any):
        """Set up the connection slots."""
        super().__init__(*args, **kwargs)
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)

    def process_request(self, request, client_address) -> None:
        """Take a slot, or close the connection at once if all are busy."""
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        """Serve the request on its thread, then give the slot back."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def _handler_for(receiver: Receiver):
    """The request handler class, bound to ``receiver`` (http.server wants a class, not an instance)."""

    class Handler(BaseHTTPRequestHandler):
        """Routes ``/wowf/v1/<route>``. Every reply is JSON; errors carry ``{"error": message}``."""
        server_version = "wow-forever"
        sys_version = ""
        timeout = 20  # seconds a connection may sit idle before it's dropped

        def log_message(self, fmt: str, *args: Any) -> None:  # pylint: disable=arguments-differ,arguments-renamed
            """Route http.server's access log to debug level (it would otherwise print every request).

            http.server calls this positionally, so naming the parameter ``fmt``
            instead of the base class's ``format`` (a built-in) is safe."""
            receiver.logger.debug("receiver %s - " + fmt, self.client_address[0], *args)

        def _send(self, status: int, body: Dict[str, Any]) -> None:
            """Reply with ``body`` as JSON."""
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _route(self) -> Optional[str]:
            """The route name after ``/wowf/v1/``, or None after replying with an error.

            Any request carrying an ``Origin`` header is refused: browsers add
            it to cross-site and script requests, the desktop app never does.
            That keeps a web page the user visits from talking to this port.
            """
            if self.headers.get("Origin") is not None:
                self._send(403, {"error": "browsers are not allowed"})
                return None
            path = self.path.split("?", 1)[0].rstrip("/")
            prefix = f"/wowf/v{API_VERSION}"
            if not path.startswith(prefix + "/"):
                self._send(404, {"error": "not found"})
                return None
            return path[len(prefix) + 1:]

        def _body(self, limit: int = MAX_OPEN_BODY) -> Optional[Dict[str, Any]]:
            """The JSON object in the request body, or None after replying with an error.

            At most ``limit`` bytes are read (a declared length beyond it is
            refused before reading anything), and a gzip body may expand to at
            most :data:`MAX_DECODED` bytes, which stops "zip bombs".
            """
            try:
                length = int(self.headers.get("Content-Length") or -1)
            except ValueError:
                length = -1
            if length < 0:
                self._send(411, {"error": "Content-Length required"})
                return None
            if length > limit:
                self._send(413, {"error": "request too large"})
                return None
            raw = self.rfile.read(length)
            if (self.headers.get("Content-Encoding") or "").lower() == "gzip":
                try:
                    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    raw = d.decompress(raw, MAX_DECODED)
                    if d.unconsumed_tail:
                        self._send(413, {"error": "request too large"})
                        return None
                except (zlib.error, gzip.BadGzipFile):
                    self._send(400, {"error": "bad gzip"})
                    return None
            try:
                body = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send(400, {"error": "body must be JSON"})
                return None
            if not isinstance(body, dict):
                self._send(400, {"error": "body must be a JSON object"})
                return None
            return body

        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            """``hello`` (open: tells the app this is a WoW: Forever display) and ``status`` (token)."""
            route = self._route()
            if route is None:
                return
            if route == "hello":
                self._send(200, {"service": "wow-forever", "api": API_VERSION, "host": socket.gethostname(),
                                 "id": receiver.install_id, "paired": receiver.paired})
                return
            if route == "status":
                device = receiver.device_for(self.headers.get("Authorization"))
                if device is None:
                    self._send(401, {"error": "not paired"})
                    return
                self._send(200, {"device": device.get("name"), "last_sync": receiver.last_sync})
                return
            self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            """``show-code`` and ``pair`` are open; ``unpair`` and ``sync`` need a device token."""
            route = self._route()
            if route is None:
                return
            if route == "show-code":
                if self._body() is None:
                    return
                self._send(200, {"ok": True, "seconds": int(receiver.request_code())})
                return
            if route == "pair":
                body = self._body()
                if body is None:
                    return
                try:
                    result = receiver.pair(str(body.get("code") or ""), str(body.get("device") or ""))
                except PermissionError:
                    self._send(429, {"error": "too many wrong codes; wait a minute for a new one"})
                    return
                except LookupError:
                    self._send(409, {"error": "The code is no longer on the panel. Show it again and retype it."})
                    return
                if result is None:
                    self._send(403, {"error": "wrong code"})
                    return
                self._send(200, result)
                return
            device = receiver.device_for(self.headers.get("Authorization"))
            if device is None:
                self._send(401, {"error": "not paired"})
                return
            if route == "unpair":
                receiver.unpair(device["id"])
                self._send(200, {"ok": True})
                return
            if route == "sync":
                body = self._body(MAX_BODY)  # only a paired device gets the big limit
                if body is None:
                    return
                try:
                    self._send(200, receiver.accept_files(body.get("files"), device))
                except ValueError as exc:
                    self._send(400, {"error": str(exc)})
                except Exception as exc:  # noqa: BLE001 - never kill the server thread
                    receiver.logger.error("Sync from %s failed: %s", device.get("name"), exc, exc_info=True)
                    self._send(500, {"error": "could not read the files"})
                return
            self._send(404, {"error": "not found"})

    return Handler
