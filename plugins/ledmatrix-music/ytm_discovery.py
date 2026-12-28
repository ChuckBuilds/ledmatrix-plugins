"""Find YouTube Music Desktop companion servers on the LAN over mDNS.

YTM Desktop 2.1.0 and later advertise the companion server as
``_ytmdesktop._tcp``. Older versions do not, and mDNS does not cross VLANs
without a reflector, so finding nothing is an ordinary result, never an error.
"""

import logging
import socket
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import requests

try:
    from zeroconf import IPVersion, ServiceBrowser, ServiceStateChange, Zeroconf
except ImportError:  # optional: the configured URL works without it
    Zeroconf = None

SERVICE_TYPE = "_ytmdesktop._tcp.local."
BROWSE_SECONDS = 3.0
PROBE_SECONDS = 1.5
_PROBE_THREADS = 16

# name: the advertised instance (the computer's hostname)
# addresses: every IPv4 address advertised, reachable from here or not
# url: the first address that answered as a companion server, or None
Companion = namedtuple("Companion", "name addresses url")


def available():
    """False if this device cannot browse at all, as opposed to finding nothing."""
    return Zeroconf is not None


def is_at(companion, url):
    """True if `url` leads to an address `companion` advertises."""
    if url == companion.url:
        return True
    try:
        return socket.gethostbyname(urlsplit(url).hostname or "") in companion.addresses
    except (OSError, ValueError):
        return False


def _is_companion(url):
    """True if a companion server with the v1 API answers at `url`."""
    try:
        response = requests.get(f"{url}/metadata", timeout=PROBE_SECONDS)
        return "v1" in response.json().get("apiVersions", [])
    except (requests.exceptions.RequestException, ValueError, AttributeError, TypeError):
        return False


def _first_reachable(addresses, port):
    """The first address answering as a companion, as a URL, or None.

    YTM Desktop advertises every interface the computer has -- VPNs, container
    bridges, point-to-point links -- in no useful order, so the first address
    is often one this device cannot reach.
    """
    urls = [f"http://{address}:{port}" for address in addresses]
    if not urls:
        return None
    with ThreadPoolExecutor(max_workers=min(len(urls), _PROBE_THREADS)) as pool:
        for url, ok in zip(urls, pool.map(_is_companion, urls)):
            if ok:
                return url
    return None


def discover(name=None, timeout=BROWSE_SECONDS, log=None):
    """Browse for companion servers. Blocks; never call from display().

    With `name`, returns as soon as that instance has been seen and ignores
    every other. Without it, listens for the whole `timeout`.
    """
    log = log or logging.getLogger(__name__)
    if Zeroconf is None:
        log.debug("zeroconf is not installed; YTM Desktop discovery is unavailable.")
        return []

    seen = []

    def on_change(zeroconf, service_type, name, state_change):
        if state_change is ServiceStateChange.Added:
            seen.append(name)

    suffix = "." + SERVICE_TYPE
    records = []
    try:
        zc = Zeroconf(ip_version=IPVersion.V4Only)
        try:
            ServiceBrowser(zc, SERVICE_TYPE, handlers=[on_change])
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if name and name + suffix in seen:
                    break
                time.sleep(0.05)
            for full_name in list(seen):
                instance = full_name[:-len(suffix)]
                if name and instance != name:
                    continue
                info = zc.get_service_info(SERVICE_TYPE, full_name, timeout=1000)
                if info:
                    records.append((instance, info.parsed_addresses(), info.port))
        finally:
            zc.close()
    except Exception as e:  # no network, port 5353 refused, malformed answer
        log.debug("YTM Desktop discovery failed: %s", e)
        return []

    return [Companion(instance, addresses, _first_reachable(addresses, port))
            for instance, addresses, port in records]
