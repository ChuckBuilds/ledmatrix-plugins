#!/usr/bin/env python3
"""wowf_sync -- push WoW: Forever character data from your gaming PC to LEDMatrix.

Runs on the computer that plays World of Warcraft: Forever. It watches the
game's ``WTF`` folder for SavedVariables written on logout or ``/reload``:

* ``LEDForeverSync.lua`` -- the companion addon's own data (XP, rested XP,
  resting, gold, mail, honor, rank, reputations, professions, durability,
  bag space, zone);
* ``TradeSkillMaster.lua`` -- a fallback many players already have: gold,
  class, professions and mail expiry, so the board shows something before
  the addon is installed.

It turns them into one JSON document and delivers it to the plugin by MQTT
(retained, so the Pi gets it even after a restart), by copying a file to the
Pi with ``scp``, or by writing a local file. Python 3.8+, standard library
only; ``paho-mqtt`` is needed for MQTT.

Examples::

    wowf_sync.py --once --print                       # show what would be sent
    wowf_sync.py --pair ledpi.local 482913             # pair with the code on the panel
    wowf_sync.py --pi                                  # watch and send to the paired Pi
    wowf_sync.py --mqtt-host 10.0.0.5                  # watch and publish
    wowf_sync.py --scp ledpi@ledpi.local:/home/ledpi/wow-forever/state.json

Settings can also come from environment variables (handy in a systemd unit):
WOWF_WTF, WOWF_MQTT_HOST, WOWF_MQTT_PORT, WOWF_MQTT_USER, WOWF_MQTT_PASSWORD,
WOWF_MQTT_TOPIC, WOWF_MQTT_TLS, WOWF_SCP, WOWF_OUT.

SavedVariables are parsed with a small Lua-table reader written for this --
nothing is ever executed.
"""

import argparse
import glob
import gzip
import json
import logging
import os
import shutil
import subprocess  # nosec B404 - only runs scp, with an argument list and no shell
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

# The Lua reader lives in the plugin (the Pi parses the same files); this
# script sits in the plugin's companion/ folder, one level below it.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wowf_savedvars as savedvars  # noqa: E402

LOG = logging.getLogger("wowf_sync")
DEFAULT_TOPIC = "ledmatrix/wow-forever/state"
WTF_GUESSES = (
    "~/Games/World of Warcraft/_forever_/WTF",
    "C:/Program Files (x86)/World of Warcraft/_forever_/WTF",
    "C:/Program Files/World of Warcraft/_forever_/WTF",
    "/Applications/World of Warcraft/_forever_/WTF",
    "~/.var/app/com.valvesoftware.Steam/data/Steam/steamapps/compatdata/*/pfx/drive_c/Program Files (x86)/"
    "World of Warcraft/_forever_/WTF",
)


# ----------------------------------------------------------------------
# sources
# ----------------------------------------------------------------------

def find_wtf(explicit: Optional[str]) -> Optional[str]:
    """The ``_forever_/WTF`` folder: ``explicit`` if given, else the first usual install location found."""
    for guess in ([explicit] if explicit else []) + list(WTF_GUESSES):
        for path in sorted(glob.glob(os.path.expanduser(guess))):
            if os.path.isdir(os.path.join(path, "Account")):
                return path
    return None


def collect(wtf: str) -> Dict[str, Any]:
    """Every character from every account folder, addon data over TSM's."""
    files = []
    for acct in sorted(glob.glob(os.path.join(wtf, "Account", "*", "SavedVariables"))):
        for name in (savedvars.TSM_FILE, savedvars.ADDON_FILE):
            path = os.path.join(acct, name)
            if not os.path.exists(path):
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    files.append((name, fh.read(), os.path.getmtime(path)))
            except OSError as exc:
                LOG.warning("Could not read %s: %s", path, exc)
    state = savedvars.build_state(files, LOG)
    state["source"] = "wowf_sync"
    state["generated_at"] = state["generated_at"] or time.time()
    return state


def source_mtimes(wtf: str) -> Tuple[float, ...]:
    """Modification times of the files we read; when this tuple changes, it's time to send."""
    paths = sorted(glob.glob(os.path.join(wtf, "Account", "*", "SavedVariables", "LEDForeverSync.lua"))
                   + glob.glob(os.path.join(wtf, "Account", "*", "SavedVariables", "TradeSkillMaster.lua")))
    out = []
    for p in paths:
        try:
            out.append(os.path.getmtime(p))
        except OSError:
            pass
    return tuple(out)


# ----------------------------------------------------------------------
# delivery
# ----------------------------------------------------------------------

MQTT_DEADLINE = 30.0  # seconds a whole MQTT delivery may take before it counts as failed


def publish_mqtt(payload: str, args: argparse.Namespace) -> bool:
    """Publish ``payload`` retained (QoS 1) to the broker with paho-mqtt.

    The whole attempt is bounded by MQTT_DEADLINE: DNS lookup, TCP connect,
    TLS handshake, MQTT CONNECT, publish and the broker's acknowledgement. An
    unreachable or stalled broker makes this return False instead of
    blocking the other destinations and the watch loop.

    How: ``connect_async`` + ``loop_start`` move all of the connecting into
    paho's network thread, and this thread only waits, on events, for the
    time that is left. (A plain ``connect()`` would block right here, and
    paho bounds its TLS handshake only by the keepalive; ``publish.single``
    can sit in its reconnect loop indefinitely.) The keepalive is set to the
    deadline too, so a network thread stuck in a stalled handshake gives up
    on its own soon after; it is stopped in the background, never waited for.

    There is deliberately no ``mosquitto_pub`` fallback: it takes the password
    as a command-line argument, which other local users can read in the
    process list.
    """
    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        LOG.error("MQTT needs paho-mqtt: pip install paho-mqtt")
        return False
    deadline = time.monotonic() + MQTT_DEADLINE
    client_id = f"wowf-sync-{os.getpid()}"
    try:  # paho-mqtt 2.x needs the callback API version; 1.x has no such argument
        client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION1, client_id=client_id)
    except AttributeError:
        client = mqtt.Client(client_id=client_id)
    connected = threading.Event()
    result = {"rc": None}

    def on_connect(_client, _userdata, _flags, rc):
        """paho calls this from its network thread once the broker answers CONNECT."""
        result["rc"] = rc
        connected.set()

    client.on_connect = on_connect
    ok = False
    try:
        if args.mqtt_user:
            client.username_pw_set(args.mqtt_user, args.mqtt_password or None)
        if args.tls:
            client.tls_set()
        client.connect_async(args.mqtt_host, args.mqtt_port, keepalive=max(5, int(MQTT_DEADLINE)))
        client.loop_start()
        if not connected.wait(max(0.0, deadline - time.monotonic())):
            LOG.error("MQTT publish to %s: not connected within %.0f s", args.mqtt_host, MQTT_DEADLINE)
            return False
        if result["rc"] != 0:
            LOG.error("MQTT broker %s refused the connection (code %s)", args.mqtt_host, result["rc"])
            return False
        info = client.publish(args.topic, payload, qos=1, retain=True)
        info.wait_for_publish(timeout=max(0.0, deadline - time.monotonic()))
        if not info.is_published():
            LOG.error("MQTT publish to %s: no acknowledgement within %.0f s", args.mqtt_host, MQTT_DEADLINE)
            return False
        ok = True
        return True
    except Exception as exc:  # noqa: BLE001 - report and retry next change
        LOG.error("MQTT publish to %s failed: %s", args.mqtt_host, exc)
        return False
    finally:
        try:
            # disconnect() tells paho's network thread to finish. After a clean
            # publish the thread exits at once, so it is joined here. After a
            # failure it may still be inside a stalled connect or handshake, so
            # it is stopped from a throwaway daemon thread instead: this call
            # returns now, and the network thread ends when its socket timeout
            # (the keepalive, about MQTT_DEADLINE) expires.
            client.disconnect()
            if ok:
                client.loop_stop()
            else:
                threading.Thread(target=client.loop_stop, name="wowf-mqtt-stop", daemon=True).start()
        except Exception:  # noqa: BLE001 - tearing down a connection that may never have opened
            LOG.debug("MQTT teardown raised; ignored")


def write_file(payload: str, path: str) -> bool:
    """Write ``payload`` to ``path`` atomically (temp file + rename), so a reader never sees half a file."""
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".wowf-", dir=os.path.dirname(os.path.abspath(path)))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(payload)
    os.replace(tmp, path)
    return True


def copy_scp(payload: str, target: str) -> bool:
    """Copy ``payload`` to ``target`` (``user@host:/path``) with ``scp``, key login only (BatchMode)."""
    tool = shutil.which("scp")
    if not tool:
        LOG.error("scp is not installed")
        return False
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        fh.write(payload)
        tmp = fh.name
    try:
        # Argument list, no shell: ``target`` can't inject shell syntax, and the
        # "--" stops a target starting with "-" being read as an scp option.
        try:
            result = subprocess.run([tool, "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", tmp, target],  # nosec B603 # nosemgrep
                                    capture_output=True, timeout=60, check=False)
        except (subprocess.TimeoutExpired, OSError) as exc:
            # A stalled or unstartable scp is a failed delivery, not a crash:
            # the other destinations still run and the watch loop retries.
            LOG.error("scp to %s failed: %s", target, exc)
            return False
        if result.returncode != 0:
            LOG.error("scp to %s failed: %s", target, result.stderr.decode(errors="replace").strip())
        return result.returncode == 0
    finally:
        os.unlink(tmp)


# ----------------------------------------------------------------------
# the plugin's own receiver ("LEDForeverSync app" transport)
# ----------------------------------------------------------------------

#: Where ``--pair`` keeps the Pi's address and the device token (owner-only, mode 0600).
TOKEN_FILE = os.path.expanduser("~/.config/ledforeversync/pairing.json")


def _pi_url(host: str, path: str) -> str:
    """``http://host:5771/wowf/v1/<path>`` from a hostname or IPv4 address, with or without a port."""
    host = host.strip().rstrip("/")
    if "://" not in host:
        host = "http://" + host
    if host.count(":") < 2:  # no port given
        host += ":5771"
    return f"{host}/wowf/v1/{path}"


def _pi_call(host: str, path: str, body: Optional[Dict[str, Any]] = None, token: Optional[str] = None,
             timeout: float = 30) -> Tuple[int, Dict[str, Any]]:
    """One request to the plugin's receiver: ``(HTTP status, JSON reply)``. Bodies are sent gzip-compressed."""
    data = None
    req = urllib.request.Request(_pi_url(host, path), method="POST" if body is not None else "GET")
    req.add_header("Content-Type", "application/json")
    if body is not None:
        data = gzip.compress(json.dumps(body).encode("utf-8"))
        req.add_header("Content-Encoding", "gzip")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, data=data, timeout=timeout) as resp:  # nosec B310 - user-given LAN host
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, {}


def pair_with_pi(host: str, code: str) -> bool:
    """Pair with the code shown on the panel and save the token to :data:`TOKEN_FILE`."""
    import socket
    status, out = _pi_call(host, "pair", {"code": code, "device": socket.gethostname()})
    if status != 200 or not out.get("token"):
        LOG.error("Pairing failed (%s): %s", status, out.get("error") or "no token")
        return False
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"host": host, "token": out["token"]}, fh)
    LOG.info("Paired with %s", host)
    return True


def send_to_pi(wtf: str) -> bool:
    """Post the raw SavedVariables to the paired Pi, which parses them itself (like the desktop app)."""
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        LOG.error("Not paired yet: run with --pair HOST CODE")
        return False
    files = []
    for acct in sorted(glob.glob(os.path.join(wtf, "Account", "*", "SavedVariables"))):
        for name in (savedvars.TSM_FILE, savedvars.ADDON_FILE):
            path = os.path.join(acct, name)
            if os.path.exists(path):
                with open(path, encoding="utf-8", errors="replace") as fh:
                    files.append({"name": name, "text": fh.read(), "mtime": os.path.getmtime(path)})
    if not files:
        LOG.warning("No SavedVariables to send yet")
        return False
    try:
        status, out = _pi_call(saved["host"], "sync", {"files": files}, saved["token"])
    except OSError as exc:
        LOG.error("Could not reach %s: %s", saved["host"], exc)
        return False
    if status != 200:
        LOG.error("The Pi refused the sync (%s): %s", status, out.get("error"))
        return False
    LOG.info("Sent to %s: %s", saved["host"], ", ".join(out.get("characters") or []))
    return True


def deliver(state: Dict[str, Any], args: argparse.Namespace) -> bool:
    """Send ``state`` everywhere the command line asked for. True only if every delivery worked."""
    payload = json.dumps(state, separators=(",", ":"), sort_keys=True)
    ok = True
    if args.print:
        print(json.dumps(state, indent=2, sort_keys=True))
    if args.out:
        ok &= write_file(payload, args.out)
    if args.scp:
        ok &= copy_scp(payload, args.scp)
    if args.mqtt_host:
        ok &= publish_mqtt(payload, args)
    if args.pi:
        ok &= send_to_pi(args.wtf_found)
    names = ", ".join(f"{c.get('name')} {c.get('surname')} ({c.get('level') or '?'})" for c in state["characters"])
    LOG.info("%s %d character(s): %s", "Sent" if ok else "Partly sent", len(state["characters"]), names)
    return ok


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Command-line options; each falls back to its ``WOWF_*`` environment variable."""
    env = os.environ.get
    p = argparse.ArgumentParser(description="Push WoW: Forever character data to the LEDMatrix plugin.")
    p.add_argument("--wtf", default=env("WOWF_WTF"), help="the _forever_/WTF folder (found automatically)")
    p.add_argument("--mqtt-host", default=env("WOWF_MQTT_HOST"))
    p.add_argument("--mqtt-port", type=int, default=int(env("WOWF_MQTT_PORT", "1883")))
    p.add_argument("--mqtt-user", default=env("WOWF_MQTT_USER"))
    p.add_argument("--mqtt-password", default=env("WOWF_MQTT_PASSWORD"))
    p.add_argument("--topic", default=env("WOWF_MQTT_TOPIC", DEFAULT_TOPIC))
    p.add_argument("--tls", action="store_true", default=env("WOWF_MQTT_TLS", "") in ("1", "true", "yes"))
    p.add_argument("--scp", default=env("WOWF_SCP"), help="user@host:/path/state.json on the Pi")
    p.add_argument("--out", default=env("WOWF_OUT"), help="also write the JSON to this local file")
    p.add_argument("--print", action="store_true", help="print the JSON")
    p.add_argument("--pair", nargs=2, metavar=("HOST", "CODE"),
                   help="pair with the plugin's receiver using the code on the panel, then exit")
    p.add_argument("--pi", action="store_true", help="send to the paired plugin (the LEDForeverSync app transport)")
    p.add_argument("--once", action="store_true", help="send once and exit")
    p.add_argument("--interval", type=float, default=5.0, help="seconds between checks for new SavedVariables")
    p.add_argument("--heartbeat", type=float, default=1800.0,
                   help="resend at least this often (seconds) so a restarted broker has the data")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    """Pair, or watch the WTF folder and deliver on every change (or once with ``--once``)."""
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    if args.pair:
        return 0 if pair_with_pi(*args.pair) else 1
    wtf = find_wtf(args.wtf)
    args.wtf_found = wtf
    if not wtf:
        LOG.error("Could not find the WoW: Forever WTF folder; pass --wtf")
        return 2
    if not (args.mqtt_host or args.scp or args.out or args.print or args.pi):
        LOG.error("Nowhere to send: give --pi, --mqtt-host, --scp, --out or --print")
        return 2
    LOG.info("Watching %s", wtf)
    last_mtimes: Optional[Tuple[float, ...]] = None
    last_sent = 0.0
    while True:
        mtimes = source_mtimes(wtf)
        due = time.time() - last_sent >= args.heartbeat
        if mtimes != last_mtimes or due:
            # SavedVariables are written in one go on logout; wait a moment so
            # a file is not read half-written.
            if mtimes != last_mtimes and last_mtimes is not None:
                time.sleep(2)
            state = collect(wtf)
            if deliver(state, args):
                last_sent = time.time()
                last_mtimes = mtimes
        if args.once:
            return 0
        time.sleep(max(1.0, args.interval))


if __name__ == "__main__":
    sys.exit(main())
