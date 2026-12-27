import socketio
import logging
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import ytm_discovery

# Ensure application-level logging is configured (as it is)
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Reduce verbosity of socketio and engineio libraries
logging.getLogger('socketio.client').setLevel(logging.WARNING)
logging.getLogger('socketio.server').setLevel(logging.WARNING)
logging.getLogger('engineio.client').setLevel(logging.WARNING)
logging.getLogger('engineio.server').setLevel(logging.WARNING)

# Define paths - must work from plugin directory
LEDMATRIX_ROOT = os.environ.get('LEDMATRIX_ROOT')
if not LEDMATRIX_ROOT:
    # Auto-detect: plugins/ledmatrix-music/../.. = LEDMatrix root
    LEDMATRIX_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
CONFIG_DIR = os.path.join(LEDMATRIX_ROOT, 'config')
CONFIG_PATH = os.path.join(CONFIG_DIR, 'config.json')
# Resolve to an absolute path
CONFIG_PATH = os.path.abspath(CONFIG_PATH)

# Path for the separate YTM authentication token file
YTM_AUTH_CONFIG_PATH = os.path.join(CONFIG_DIR, 'ytm_auth.json')
YTM_AUTH_CONFIG_PATH = os.path.abspath(YTM_AUTH_CONFIG_PATH)

class YTMClient:
    # Reconnect backoff. The companion app not running is an ordinary state --
    # the user simply does not have YouTube Music open -- but the poll loop
    # asked for a reconnect every cycle regardless, so an unreachable server
    # was retried every ~2s forever. Measured on a live device that was 13,298
    # error lines in 12 hours, roughly 34,000 a day, which buries every other
    # error in the journal.
    _RECONNECT_BACKOFF_BASE = 5.0     # seconds, after the first failure
    _RECONNECT_BACKOFF_MAX = 300.0    # cap: retry at least every 5 minutes

    # mDNS fallback state, set by load_config() and connect_client().
    auto_discover = True
    companion_name = None   # the instance that issued our token
    _active_url = None      # where the token was issued, or last worked
    _not_issuer_url = None  # configured address known not to have issued it
    _refused = False        # the last attempt reached a companion that said no

    def __init__(self, update_callback=None, logger=None):
        # Default to this module's logger, never the root one. Logging through
        # `self._log.error(...)` put these records on the root logger, which is
        # why they appeared as "root" in the journal: outside the plugin's
        # logger, so a user could not lower their level to quiet them.
        self._log = logger or logging.getLogger(__name__)
        self._consecutive_failures = 0
        self._next_retry_at = 0.0
        self._warned_missing_token = False
        self.base_url = None
        self.ytm_token = None
        self._config_stamp = self._config_files_stamp()
        self.load_config() # Loads URL and token
        # Reconnection is disabled deliberately. socketio.Client runs its own
        # infinite reconnect loop after an established connection drops, at
        # 1-10s intervals, which knows nothing about _next_retry_at -- so a
        # companion that quit mid-session would be retried on a schedule this
        # class had no say in. connect_client() owns retry timing; the poll
        # loop calls it, and the backoff applies uniformly whether the
        # connection never came up or came up and went away.
        #
        # skip_utf8_validation: websocket-client checks every text frame's
        # UTF-8 in pure Python unless wsaccel is installed, holding the GIL
        # throughout. The companion pushes its whole player state every few
        # seconds while music plays, and on a Pi 4 that check was ~16% of the
        # display process's GIL time and stalled ~8% of scroll frames. The
        # payload is decoded and parsed as JSON right after, which rejects
        # anything malformed anyway.
        self.sio = socketio.Client(
            logger=False,
            engineio_logger=False,
            reconnection=False,
            websocket_extra_options={'skip_utf8_validation': True},
        )
        self.last_known_track_data = None
        self.is_connected = False
        self._data_lock = threading.Lock()
        self._connection_event = threading.Event()
        self.external_update_callback = update_callback
        # For offloading external_update_callback to prevent blocking socketio thread
        self._callback_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ytm_callback_worker')

        @self.sio.event(namespace='/api/v1/realtime')
        def connect():
            self._log.info(f"Successfully connected to YTM Companion Socket.IO server at {self.sio.connection_url} on namespace /api/v1/realtime")
            self.is_connected = True
            self._connection_event.set()

        @self.sio.event(namespace='/api/v1/realtime')
        def connect_error(data):
            # Debug only: connect_client() reports the failure once, with
            # backoff. Logging here as well produced two ERROR lines per
            # attempt for a condition that is usually just "app not running".
            self._log.debug("YTM Companion Socket.IO connection failed for namespace /api/v1/realtime: %s", data)
            # A refusal by the server carries an object; a connection that
            # never got that far carries a string.
            self._refused = isinstance(data, dict)
            self.is_connected = False
            self._connection_event.set()

        @self.sio.event(namespace='/api/v1/realtime')
        def disconnect():
            self._log.info(f"Disconnected from YTM Companion Socket.IO server at {self.sio.connection_url} on namespace /api/v1/realtime")
            self.is_connected = False

        @self.sio.on('state-update', namespace='/api/v1/realtime')
        def on_state_update(data):
            # --- TEMPORARY DIAGNOSTIC LOGGING ---
            # --- END TEMPORARY DIAGNOSTIC LOGGING ---

            # Always update the full last_known_track_data for polling purposes
            with self._data_lock:
                self.last_known_track_data = data

            # Rich diagnostic logging of incoming event. Assigned before the
            # try: a payload carrying "video": null makes .get() return None
            # rather than {}, so the nested .get() raised, the bare except
            # swallowed it, and `title` below was never bound -- an
            # UnboundLocalError that skipped the callback entirely and silently
            # dropped the track change. Diagnostics must not gate delivery.
            title = author = 'N/A'
            is_playing = None
            try:
                video = data.get('video') if isinstance(data, dict) else None
                player = data.get('player') if isinstance(data, dict) else None
                if isinstance(video, dict):
                    title = video.get('title', 'N/A')
                    author = video.get('author', 'N/A')
                if isinstance(player, dict):
                    is_playing = player.get('trackState') == 1
                self._log.debug(f"[YTMClient] socket event received: title='{title}', artist='{author}', is_playing={is_playing}")
            except Exception as diag_ex:
                self._log.debug("Could not read YTM event for logging: %s", diag_ex)

            if self.external_update_callback:
                self._log.debug(f"--> Submitting YTM external_update_callback for title: {title} to executor")
                try:
                    # Offload the callback to the executor
                    self._callback_executor.submit(self.external_update_callback, data)
                except Exception as cb_ex:
                    self._log.error(f"Error submitting YTMClient external_update_callback to executor: {cb_ex}")

    def load_config(self):
        default_url = "http://localhost:9863"
        self.base_url = default_url # Start with default
        self.auto_discover = True
        self.companion_name = None
        self._active_url = None
        self._not_issuer_url = None
        
        # Load base_url from main config.json
        if not os.path.exists(CONFIG_PATH):
            self._log.warning(f"Main config file not found at {CONFIG_PATH}. Using default YTM URL: {self.base_url}")
        else:
            try:
                with open(CONFIG_PATH, 'r') as f:
                    loaded_config = json.load(f)
                    # Prefer plugin-scoped config
                    plugin_cfg = loaded_config.get("ledmatrix-music", {})
                    self.base_url = plugin_cfg.get("ytm_companion_url", default_url)
                    self.auto_discover = plugin_cfg.get("ytm_auto_discover", True)
                    if not self.base_url:
                        self._log.warning("ytm_companion_url missing or empty in config.json ledmatrix-music section, using default.")
                        self.base_url = default_url
            except json.JSONDecodeError:
                self._log.error(f"Error decoding JSON from main config {CONFIG_PATH}. Using default YTM URL.")
            except Exception as e:
                self._log.error(f"Error loading ytm_companion_url from main config {CONFIG_PATH}: {e}. Using default YTM URL.")

        self._log.debug(f"YTM Companion URL set to: {self.base_url}")

        if self.base_url and self.base_url.startswith("ws://"):
            self.base_url = "http://" + self.base_url[5:]
        elif self.base_url and self.base_url.startswith("wss://"):
            self.base_url = "https://" + self.base_url[6:]

        # Load ytm_token from ytm_auth.json
        self.ytm_token = None # Reset token before trying to load
        if os.path.exists(YTM_AUTH_CONFIG_PATH):
            try:
                with open(YTM_AUTH_CONFIG_PATH, 'r') as f:
                    auth_data = json.load(f)
                    self.ytm_token = auth_data.get("YTM_COMPANION_TOKEN")
                    self.companion_name = auth_data.get("YTM_COMPANION_NAME")
                    self._active_url = auth_data.get("YTM_COMPANION_URL")
                    self._not_issuer_url = auth_data.get("YTM_NOT_ISSUER_URL")
                    if self.ytm_token:
                        # A token appeared; allow the missing-token
                        # warning to fire again if it later goes away.
                        self._warned_missing_token = False
                if self.ytm_token:
                    self._log.info(f"YTM Companion token loaded from {YTM_AUTH_CONFIG_PATH}.")
                else:
                    self._log.warning(f"YTM_COMPANION_TOKEN not found in {YTM_AUTH_CONFIG_PATH}. YTM features may be limited or disabled.")
            except json.JSONDecodeError:
                self._log.error(f"Error decoding JSON from YTM auth file {YTM_AUTH_CONFIG_PATH}. YTM features may be limited or disabled.")
            except Exception as e:
                self._log.error(f"Error loading YTM auth config {YTM_AUTH_CONFIG_PATH}: {e}. YTM features may be limited or disabled.")
        else:
            self._log.warning(f"YTM auth file not found at {YTM_AUTH_CONFIG_PATH}. Run the authentication script to generate it. YTM features may be limited or disabled.")

    @staticmethod
    def _config_files_stamp():
        """Modification times of the two files load_config() reads."""
        stamp = []
        for path in (CONFIG_PATH, YTM_AUTH_CONFIG_PATH):
            try:
                stamp.append(os.path.getmtime(path))
            except OSError:
                stamp.append(None)
        return tuple(stamp)

    def _reload_config_if_changed(self):
        """Pick up a new companion URL or token without a service restart.

        load_config() used to run only in __init__, so a URL saved in the web
        UI or a token written by the authentication script was ignored until
        the display service restarted -- meanwhile the client kept retrying
        the stale address (or the rejected token) and the screen said
        "Nothing Playing". Checked before each connect attempt; a changed
        URL or token also clears the backoff so the new one is tried now.
        """
        stamp = self._config_files_stamp()
        if stamp == self._config_stamp:
            return
        self._config_stamp = stamp
        old = (self.base_url, self.ytm_token, self.auto_discover)
        self.load_config()
        if (self.base_url, self.ytm_token, self.auto_discover) != old:
            self._log.info("YTM Companion URL or token changed; reconnecting to %s",
                           self.base_url)
            self._consecutive_failures = 0
            self._next_retry_at = 0.0

    def _note_connect_failure(self, reason, refused_by=None):
        """Record a failed attempt and schedule the next one.

        The first failure is worth a warning -- something the user asked for is
        not working. Repeats are not: they say nothing new, and at one every
        couple of seconds they drown the log. Subsequent failures go to debug
        and the retry interval grows, so a companion that is simply not running
        costs a handful of lines an hour instead of thousands.
        """
        self._consecutive_failures += 1
        # Cap the exponent before multiplying. 2 ** n is an exact int that
        # never overflows, but BASE * it is a float, and past n = 1024 that
        # raised OverflowError -- after ~1,025 failures in a row, about 3.5
        # days of the companion being off at the 300 s cap. The exception
        # escaped connect_client() and killed the poll thread on every
        # attempt from then on: ~17,000 tracebacks a day on a live Pi until a
        # restart reset the count. The cap is reached by n = 7 anyway.
        exponent = min(self._consecutive_failures - 1, 16)
        delay = min(
            self._RECONNECT_BACKOFF_BASE * (2 ** exponent),
            self._RECONNECT_BACKOFF_MAX,
        )
        self._next_retry_at = time.monotonic() + delay
        if self._consecutive_failures == 1 and refused_by:
            self._log.warning(
                "YTM Desktop at %s refused this display's saved token. Run YouTube "
                "Music Authentication again to get a new one.", refused_by)
        elif self._consecutive_failures == 1:
            self._log.warning(
                "Could not reach the YTM Companion at %s (%s). Is YouTube Music "
                "Desktop running with the companion server enabled? Retrying in "
                "%.0fs, backing off to %.0fs while it stays unreachable.",
                self.base_url, reason, delay, self._RECONNECT_BACKOFF_MAX)
        else:
            self._log.debug(
                "YTM still unreachable (%s), attempt %d; next retry in %.0fs",
                reason, self._consecutive_failures, delay)

    def _note_connect_success(self):
        """Clear the backoff, and say so if we had been failing."""
        if self._consecutive_failures:
            self._log.info("YTM Companion reachable again after %d failed attempt(s)",
                           self._consecutive_failures)
        self._consecutive_failures = 0
        self._next_retry_at = 0.0

    def connect_client(self, timeout=10):
        if not self.is_connected:
            self._reload_config_if_changed()

        if not self.ytm_token:
            # Once per client, not once per poll cycle. This branch sits ahead
            # of the backoff gate below, so warning here every time recreated
            # the very flood this class now avoids -- just for "not
            # authenticated" instead of "not reachable".
            if not self._warned_missing_token:
                self._warned_missing_token = True
                self._log.warning(
                    "No YTM token loaded, so YouTube Music cannot be reached. Run "
                    "the authentication script to generate one. Not repeating this.")
            else:
                self._log.debug("Still no YTM token loaded; skipping connect.")
            self.is_connected = False
            return False

        if self.is_connected:
            self._log.debug("YTM client already connected.")
            return True

        # Honour the backoff. The poll loop asks every cycle whether it can
        # reconnect; without this it would retry every couple of seconds for as
        # long as the companion stays down.
        remaining = self._next_retry_at - time.monotonic()
        if remaining > 0:
            self._log.debug("Skipping YTM reconnect for another %.0fs (backing off)",
                            remaining)
            return False

        tried = []
        reason = None
        refused_by = None
        for url in self._candidate_urls(tried):
            tried.append(url)
            error = self._try_connect(url, timeout)
            if error is None:
                self._active_url = url
                self._note_connect_success()
                return True
            # Report the configured address's failure, not a fallback's: it is
            # the one the user can act on.
            if reason is None or url == self.base_url:
                reason = error
            if self._refused:
                refused_by = url

        self._note_connect_failure(reason, refused_by)
        return False

    def _candidate_urls(self, tried):
        """Addresses to try, best first; browses mDNS only if the others fail.

        Lazy on purpose: discovery takes seconds, and is reached only when the
        caller has come back for another address.
        """
        if self._active_url and self._active_url != self.base_url:
            yield self._active_url
        # Authentication may have fallen back from the configured computer to
        # another one, whose token the configured one must not be sent. Changing
        # the setting afterwards makes it a different address, which is tried.
        if self.base_url.rstrip("/") != self._not_issuer_url:
            yield self.base_url

        # Only the computer that issued the token is looked for. Any other one
        # would reject it, and should not be sent it.
        if not self.auto_discover or not self.companion_name:
            return
        for companion in ytm_discovery.discover(self.companion_name, log=self._log):
            if companion.url and companion.url not in tried:
                self._log.info("Found YTM Desktop '%s' on the network at %s",
                               companion.name, companion.url)
                yield companion.url

    def _try_connect(self, url, timeout):
        """Connect to one address. Returns None on success, else the reason."""
        self._log.debug("Attempting to connect to YTM Socket.IO server: %s", url)
        self._refused = False
        try:
            self._connection_event.clear()
            self.sio.connect(
                url,
                transports=['websocket'],
                wait_timeout=timeout,
                namespaces=['/api/v1/realtime'],
                auth={"token": self.ytm_token}
            )
            event_wait_timeout = timeout + 5
            if not self._connection_event.wait(timeout=event_wait_timeout):
                self.is_connected = False
                return f"no connection event within {event_wait_timeout}s"
            if not self.is_connected:
                # connect_error fired; it recorded the reason.
                return "server rejected the connection"
            return None
        except socketio.exceptions.ConnectionError as e:
            self.is_connected = False
            return e
        except Exception as e:
            self.is_connected = False
            self._log.error("Unexpected error during YTM Socket.IO connection: %s",
                            e, exc_info=True)
            return e

    def is_available(self):
        if not self.ytm_token:
            return False
        return self.is_connected

    def get_current_track(self):
        if not self.is_connected:
            return None

        with self._data_lock:
            if self.last_known_track_data:
                return self.last_known_track_data
            else:
                return None

    def disconnect_client(self):
        if self.is_connected:
            self.sio.disconnect()
            self._log.info("YTM Socket.IO client disconnected.")
            self.is_connected = False
        else:
            self._log.debug("YTM Socket.IO client already disconnected or not connected.")

    def shutdown(self):
        """Shuts down the callback executor."""
        self._log.info("YTMClient: Shutting down callback executor...")
        if self._callback_executor:
            self._callback_executor.shutdown(wait=True) # Wait for pending tasks to complete
            self._callback_executor = None # Clear reference
            self._log.info("YTMClient: Callback executor shut down.")
        else:
            self._log.debug("YTMClient: Callback executor already None or not initialized.")

# Example Usage (for testing - needs to be adapted for Socket.IO async nature)
# if __name__ == '__main__':
# client = YTMClient()
# if client.connect_client(): 
# print("YTM Server is available (Socket.IO).")
# try:
# for _ in range(10): # Poll for a few seconds
# track = client.get_current_track()
# if track:
# print(json.dumps(track, indent=2))
# else:
# print("No track currently playing or error fetching (Socket.IO).")
# time.sleep(2)
# finally:
# client.disconnect_client()
# else:
# print(f"YTM Server not available at {client.base_url} (Socket.IO). Is YTMD running with companion server enabled and token generated?")
