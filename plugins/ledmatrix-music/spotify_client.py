import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.exceptions import SpotifyException, SpotifyOauthError
from spotipy.oauth2 import SpotifyOAuth
import logging
import json
import os
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Suppress spotipy.cache_handler warnings about not being able to write cache
logging.getLogger('spotipy.cache_handler').setLevel(logging.ERROR)

# Define paths - must work from plugin directory
LEDMATRIX_ROOT = os.environ.get('LEDMATRIX_ROOT')
if not LEDMATRIX_ROOT:
    # Auto-detect: plugins/ledmatrix-music/../.. = LEDMatrix root
    LEDMATRIX_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
CONFIG_DIR = os.path.join(LEDMATRIX_ROOT, 'config')
SECRETS_PATH = os.path.join(CONFIG_DIR, 'config_secrets.json')
SPOTIFY_AUTH_CACHE_PATH = os.path.join(CONFIG_DIR, 'spotify_auth.json') # Explicit cache path for token

# Resolve to absolute paths
CONFIG_DIR = os.path.abspath(CONFIG_DIR)
SECRETS_PATH = os.path.abspath(SECRETS_PATH)
SPOTIFY_AUTH_CACHE_PATH = os.path.abspath(SPOTIFY_AUTH_CACHE_PATH)

def _modified(path):
    """When `path` last changed, or None if it cannot be read."""
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


class _LoginFile(CacheFileHandler):
    """The saved login, remembering which version of the file is in use.

    spotipy rewrites the file itself when it renews the login, so a changed
    file alone does not mean that the user signed in again.
    """

    stamp = None

    def get_cached_token(self):
        self.stamp = _modified(self.cache_path)  # before reading, not after
        return super().get_cached_token()

    def save_token_to_cache(self, token_info):
        super().save_token_to_cache(token_info)
        self.stamp = _modified(self.cache_path)

    def changed(self):
        return self.stamp != _modified(self.cache_path)


class _SavedLogin(SpotifyOAuth):
    """SpotifyOAuth that uses the saved login and never asks for a new one.

    Without a usable token spotipy prompts on stdin, which a service does not
    have. Signing in is authenticate_spotify.py's job.
    """

    def get_auth_response(self, open_browser=None):
        raise SpotifyOauthError("no usable saved login", error="invalid_grant")


def _session():
    """A session that retries server errors, but returns a 429 straight away.

    spotipy's own session sleeps for the whole Retry-After inside the call, up
    to three times over. That can be hours once a quota is used up, with the
    polling thread stuck for all of it.
    """
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(
        total=3, connect=None, read=False, status=3, backoff_factor=0.3,
        status_forcelist=(500, 502, 503, 504),
        respect_retry_after_header=False, raise_on_status=False)))
    return session


class SpotifyClient:
    _BACKOFF_BASE = 5.0     # seconds, after the first failure
    _BACKOFF_MAX = 300.0    # cap, unless Spotify asks for longer

    def __init__(self, logger=None):
        self._log = logger or logging.getLogger(__name__)
        # The user has to sign in again; nothing else will help.
        self.login_required = False
        self._failures = 0
        self._next_call_at = 0.0
        self._problem = None
        self._limited = False
        self._login = _LoginFile(cache_path=SPOTIFY_AUTH_CACHE_PATH)
        self._login.get_cached_token()
        self._secrets_stamp = _modified(SECRETS_PATH)
        self.client_id = None
        self.client_secret = None
        self.redirect_uri = None
        self.scope = "user-read-currently-playing user-read-playback-state"
        self.sp = None
        self.load_credentials()
        if self.client_id and self.client_secret and self.redirect_uri:
            # Attempt to authenticate once using the cache path
            self._authenticate()
        else:
            logging.warning("Spotify credentials not loaded. Spotify client will not be functional.")

    def load_credentials(self):
        if not os.path.exists(SECRETS_PATH):
            logging.error(f"Secrets file not found at {SECRETS_PATH}. Spotify features will be unavailable.")
            return

        try:
            with open(SECRETS_PATH, 'r') as f:
                secrets = json.load(f)
                
                # Try new location first: ledmatrix-music plugin section with new field names
                plugin_secrets = secrets.get("ledmatrix-music", {})
                self.client_id = plugin_secrets.get("spotify_client_id")
                self.client_secret = plugin_secrets.get("spotify_client_secret")
                self.redirect_uri = plugin_secrets.get("spotify_redirect_uri")
                
                # Fall back to old location: music section with old field names (backward compatibility)
                if not all([self.client_id, self.client_secret]):
                    music_secrets = secrets.get("music", {})
                    if not self.client_id:
                        self.client_id = music_secrets.get("SPOTIFY_CLIENT_ID")
                    if not self.client_secret:
                        self.client_secret = music_secrets.get("SPOTIFY_CLIENT_SECRET")
                    if not self.redirect_uri:
                        self.redirect_uri = music_secrets.get("SPOTIFY_REDIRECT_URI")
                
                # Default redirect URI if not found anywhere
                if not self.redirect_uri:
                    self.redirect_uri = "http://127.0.0.1:8888/callback"
                
                if not all([self.client_id, self.client_secret, self.redirect_uri]):
                    logging.warning("One or more Spotify credentials missing in config_secrets.json. Spotify will be unavailable.")
        except json.JSONDecodeError:
            logging.error(f"Error decoding JSON from {SECRETS_PATH}. Spotify will be unavailable.")
        except Exception as e:
            logging.error(f"Error loading Spotify credentials: {e}. Spotify will be unavailable.")

    def _authenticate(self):
        """Initializes Spotipy with SpotifyOAuth, relying on a cached token."""
        if not self.client_id or not self.client_secret or not self.redirect_uri:
            logging.warning("Cannot authenticate Spotify: credentials missing.")
            return

        # ---- START DIAGNOSTIC BLOCK ----
        logging.info(f"SpotifyClient using cache path: {SPOTIFY_AUTH_CACHE_PATH}")
        if os.path.exists(SPOTIFY_AUTH_CACHE_PATH):
            logging.info(f"DIAG: Cache file {SPOTIFY_AUTH_CACHE_PATH} EXISTS.")
            # Log effective UID of the current process
            euid = os.geteuid()
            logging.info(f"DIAG: Current process Effective UID: {euid}")
            
            try:
                stat_info = os.stat(SPOTIFY_AUTH_CACHE_PATH)
                logging.info(f"DIAG: Cache file stat: UID={stat_info.st_uid}, GID={stat_info.st_gid}, Mode={oct(stat_info.st_mode)}")
                
                # Explicit check if EUID is the owner and has read permission
                if euid == stat_info.st_uid and (stat_info.st_mode & 0o400): # 0o400 is S_IRUSR
                    logging.info("DIAG: Effective UID is owner AND has read permission (stat).")
                elif (stat_info.st_mode & 0o040) and euid in os.getgroups(): # Check group read
                     logging.info("DIAG: Effective UID is in group AND group has read permission (stat).")
                elif stat_info.st_mode & 0o004: # Check other read
                     logging.info("DIAG: Others have read permission (stat).")
                else:
                    logging.warning("DIAG: Stat check indicates NO READ PERMISSION for effective UID.")

                # Attempt to open and read directly. Log only the size: the
                # file holds the live access and refresh tokens.
                with open(SPOTIFY_AUTH_CACHE_PATH, 'r') as f_test:
                    content = f_test.read()
                    logging.info(f"DIAG: Cache file manual read successful ({len(content)} chars).")
                    if not content.strip():
                        logging.warning("DIAG: Cache file IS EMPTY or whitespace only (manual inspection).")
            except Exception as e_diag:
                logging.error(f"DIAG: Error during diagnostic check/read of cache file: {e_diag}")
        else:
            logging.warning(f"DIAG: Cache file {SPOTIFY_AUTH_CACHE_PATH} does NOT exist when _authenticate is called.")
        # ---- END DIAGNOSTIC BLOCK ----

        try:
            # Use the explicit cache path. Spotipy will try to load/refresh token from here.
            auth_manager = _SavedLogin(
                client_id=self.client_id,
                client_secret=self.client_secret,
                redirect_uri=self.redirect_uri,
                scope=self.scope,
                cache_handler=self._login,
                requests_timeout=10,  # renewing the login has no limit by default
                open_browser=False
            )
            self.sp = spotipy.Spotify(auth_manager=auth_manager, requests_session=_session())
            
            # No request here: the first poll finds out whether the login still
            # works. Asking now made a network that was not up yet, as on boot,
            # look like a bad login and left Spotify off until a restart.
            if self._login.get_cached_token():
                self.login_required = False
                logging.info("Spotify client initialized with the saved login.")
            else:
                self._need_login("There is no saved Spotify login.")
        except Exception as e:
            logging.warning(f"Spotify client initialization failed: {e}.")
            self.sp = None

    def is_authenticated(self):
        """True unless setup is missing or the user has to sign in again."""
        return self.sp is not None and not self.login_required

    def _reload_if_changed(self):
        """Pick up a new login or credentials without a service restart.

        Compared with what the failed request used, so a change saved before or
        during it counts. Not needed while all is well: every request reads the
        login file, and credentials only matter once they stop working.
        """
        if self.is_authenticated() and not self._failures:
            return
        if self._secrets_stamp == _modified(SECRETS_PATH) and not self._login.changed():
            return
        self._log.info("Spotify login or credentials changed; trying again.")
        app = self.client_id
        self.sp = None
        self.login_required = False
        self._secrets_stamp = _modified(SECRETS_PATH)
        self._login.get_cached_token()
        self.load_credentials()
        if not (self._limited and self.client_id == app):
            # A limit is on the app, and a new login does not lift it.
            self._limited = False
            self._failures, self._next_call_at, self._problem = 0, 0.0, None
        if self.client_id and self.client_secret and self.redirect_uri:
            self._authenticate()

    def limited_for(self):
        """Seconds until the next try if Spotify is limiting requests, else None.

        Never less than 1: the limit is over once a request works, not before.
        """
        if not self._limited:
            return None
        return max(1.0, self._next_call_at - time.monotonic())

    def _need_login(self, why):
        self.login_required = True
        self._limited = False
        self._log.warning(
            "%s Run Spotify Authentication from the plugin's settings to sign "
            "in. Spotify is off until then.", why)

    def _back_off(self, problem, detail, delay=None, limited=False):
        """Leave Spotify alone for a while, and say why once per problem."""
        self._failures += 1
        self._limited = limited
        wait = min(self._BACKOFF_BASE * 2 ** min(self._failures - 1, 16), self._BACKOFF_MAX)
        wait = max(wait, delay or 0)
        self._next_call_at = time.monotonic() + wait
        level = logging.DEBUG if problem == self._problem else logging.WARNING
        self._problem = problem
        self._log.log(level, "%s Trying again in %.0fs. (%s)", problem, wait, detail)

    # Removed get_auth_url method - this is now handled by authenticate_spotify.py

    def get_current_track(self):
        """The current playback, or None if nothing plays or Spotify is unavailable."""
        self._reload_if_changed()
        if not self.is_authenticated() or time.monotonic() < self._next_call_at:
            return None

        try:
            track_info = self._playback()
        except SpotifyOauthError as e:
            if e.error == "invalid_grant":
                # Expired, revoked and replaced logins all look like this.
                self._need_login("The Spotify login has expired or was revoked. "
                                 "Spotify ends every login after 6 months.")
            elif e.error == "invalid_client":
                self._back_off("Spotify does not accept the client ID or secret; check both "
                               "in the plugin's settings.", e)
            else:
                self._back_off("Spotify could not renew the login.", e)
            return None
        except SpotifyException as e:
            self._handle_api_error(e)
            return None
        except Exception as e:  # network, or an answer that is not JSON
            self._back_off("Could not reach Spotify.", e)
            return None

        if self._failures:
            self._log.info("Spotify is working again.")
            self._failures, self._problem, self._limited = 0, None, False
        return track_info if track_info and track_info.get('item') else None

    def _playback(self):
        try:
            return self.sp.current_playback()
        except SpotifyException as e:
            if e.http_status != 401:
                raise
        # The token was refused before its time: revoked, or this computer's
        # clock is wrong. Renewing it tells the two apart.
        auth = self.sp.auth_manager
        auth.refresh_access_token(auth.cache_handler.get_cached_token()["refresh_token"])
        return self.sp.current_playback()

    def _handle_api_error(self, e):
        if e.http_status == 429:
            headers = e.headers or {}
            try:
                delay = int(headers.get("Retry-After"))
            except (TypeError, ValueError):
                delay = 60
            if e.reason == "QUOTA_EXCEEDED":
                self._back_off("Your Spotify developer account has used up its quota.", e, delay,
                               limited=True)
            else:
                self._back_off("Spotify is limiting requests; a longer polling interval "
                               "helps.", e, delay, limited=True)
        elif e.http_status == 403:
            self._back_off("Spotify refused access. The app's owner needs Spotify Premium, and "
                           "your account must be on the app's user list in the Spotify "
                           "developer dashboard.", e)
        else:
            self._back_off(f"Spotify answered with an error ({e.http_status}).", e)

# Example Usage (for testing, adapt to new auth flow)
# if __name__ == '__main__':
#     # First, ensure you have run authenticate_spotify.py successfully as the user.
#     client = SpotifyClient()
#     if client.is_authenticated():
#         print("Spotify client is authenticated.")
#         track = client.get_current_track()
#         if track:
#             print(json.dumps(track, indent=2))
#         else:
#             print("No track currently playing or error fetching.")
#     else:
#         print("Spotify client not authenticated. Please run src/authenticate_spotify.py as the correct user.")
