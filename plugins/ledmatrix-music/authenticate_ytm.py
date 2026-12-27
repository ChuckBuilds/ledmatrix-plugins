import requests
import json
import os
import logging
import secrets
import socket
import sys
from urllib.parse import urlsplit

import ytm_discovery

# Setup basic logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Define paths - must work from plugin directory
LEDMATRIX_ROOT = os.environ.get('LEDMATRIX_ROOT')
if not LEDMATRIX_ROOT:
    # Auto-detect: plugins/ledmatrix-music/../.. = LEDMatrix root
    LEDMATRIX_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
CONFIG_DIR = os.path.join(LEDMATRIX_ROOT, 'config')
CONFIG_PATH = os.path.join(CONFIG_DIR, 'config.json')
YTM_AUTH_CONFIG_PATH = os.path.join(CONFIG_DIR, 'ytm_auth.json')

# Resolve to absolute paths
CONFIG_DIR = os.path.abspath(CONFIG_DIR)
CONFIG_PATH = os.path.abspath(CONFIG_PATH)
YTM_AUTH_CONFIG_PATH = os.path.abspath(YTM_AUTH_CONFIG_PATH)

# YTM Companion App Constants (copied from ytm_client.py)
YTM_APP_ID_BASE = "ledmatrixcontroller"
YTM_APP_NAME_BASE = "LEDMatrixController"
YTM_APP_VERSION = "1.0.0"

def load_or_create_app_id_suffix():
    """Loads this installation's persisted hex suffix from ytm_auth.json, generating
    and saving one if it doesn't exist yet.

    YTM Desktop App's companion server keys authorized apps by appId. Without a
    per-installation suffix, every LEDMatrix display would register the same appId,
    so authenticating a second display would overwrite the first display's
    authorization in YTMD instead of adding a new entry.
    """
    if os.path.exists(YTM_AUTH_CONFIG_PATH):
        try:
            with open(YTM_AUTH_CONFIG_PATH, 'r') as f:
                auth_data = json.load(f)
                suffix = auth_data.get("YTM_APP_ID_SUFFIX")
                if suffix:
                    return suffix
        except (json.JSONDecodeError, OSError) as e:
            logging.warning(f"Could not read existing YTM auth file to load app ID suffix: {e}")

    suffix = secrets.token_hex(3)
    logging.info(f"Generated new YTM companion app ID suffix for this installation: {suffix}")
    _save_app_id_suffix(suffix)
    return suffix

def _save_app_id_suffix(suffix):
    """Persists the app ID suffix to ytm_auth.json, preserving any existing token."""
    if not os.path.exists(CONFIG_DIR):
        try:
            os.makedirs(CONFIG_DIR)
        except OSError as e:
            logging.error(f"Could not create config directory {CONFIG_DIR}: {e}")
            return

    auth_data = {}
    if os.path.exists(YTM_AUTH_CONFIG_PATH):
        try:
            with open(YTM_AUTH_CONFIG_PATH, 'r') as f:
                auth_data = json.load(f)
        except (json.JSONDecodeError, OSError):
            auth_data = {}

    auth_data["YTM_APP_ID_SUFFIX"] = suffix

    try:
        with open(YTM_AUTH_CONFIG_PATH, 'w') as f:
            json.dump(auth_data, f, indent=4)
    except Exception as e:
        logging.error(f"Error saving YTM app ID suffix to {YTM_AUTH_CONFIG_PATH}: {e}")

def load_ytm_companion_url():
    """Loads ytm_companion_url from ledmatrix-music section of config.json"""
    default_url = "http://localhost:9863"
    base_url = default_url

    if not os.path.exists(CONFIG_PATH):
        logging.warning(f"Main config file not found at {CONFIG_PATH}. Using default YTM URL: {base_url}")
        return base_url

    try:
        with open(CONFIG_PATH, 'r') as f:
            loaded_config = json.load(f)
            plugin_cfg = loaded_config.get("ledmatrix-music", {})
            base_url = plugin_cfg.get("ytm_companion_url", default_url)
            if not base_url:
                logging.warning("ytm_companion_url missing or empty in config.json ledmatrix-music section. Using default.")
                base_url = default_url
    except json.JSONDecodeError:
        logging.error(f"Error decoding JSON from main config {CONFIG_PATH}. Using default YTM URL.")
        base_url = default_url
    except Exception as e:
        logging.error(f"Error loading ytm_companion_url from main config {CONFIG_PATH}: {e}. Using default YTM URL.")
        base_url = default_url
    
    logging.info(f"YTM Companion URL set to: {base_url}")
    
    if base_url.startswith("ws://"):
        base_url = "http://" + base_url[5:]
    elif base_url.startswith("wss://"):
        base_url = "https://" + base_url[6:]
    return base_url

def load_auto_discover():
    """Whether to look for YTM Desktop over mDNS (ytm_auto_discover, on by default)."""
    try:
        with open(CONFIG_PATH, 'r') as f:
            return json.load(f).get("ledmatrix-music", {}).get("ytm_auto_discover", True)
    except (OSError, ValueError, AttributeError):
        return True

# What to tell the user for each error code the companion server documents.
_AUTH_ERRORS = {
    "AUTHORIZATION_DISABLED": (
        "YTM Desktop is not accepting new devices. In its settings, under Integrations, "
        "turn on companion authorization, then try again within 5 minutes."),
    "AUTHORIZATION_DENIED": (
        "The request was denied, or not approved in YTM Desktop within 30 seconds."),
    "AUTHORIZATION_TOO_MANY": (
        "YTM Desktop has too many authorization requests open. Close them and try again."),
}

class AuthError(Exception):
    """Authentication failed; the message is meant for the user."""

def _post(base_url, path, payload, timeout):
    """POST to the companion's auth API and return its JSON, or raise AuthError."""
    try:
        response = requests.post(f"{base_url}/api/v1/auth/{path}", json=payload, timeout=timeout)
    except requests.exceptions.Timeout:
        raise AuthError(f"YTM Desktop at {base_url} did not answer in time.")
    except requests.exceptions.RequestException as e:
        logging.debug("Request to %s failed: %s", base_url, e)
        raise AuthError(f"Could not reach YTM Desktop at {base_url}. Is it running, "
                        "with the companion server turned on?")
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        data = {}
    if not response.ok:
        raise AuthError(_AUTH_ERRORS.get(data.get("code")) or
                        f"YTM Desktop at {base_url} refused the request "
                        f"({data.get('message') or response.status_code}).")
    return data

def _request_auth_code(base_url, app_id, app_name):
    """Requests an authentication code from the YTM Companion server."""
    logging.info(f"Requesting auth code from {base_url} with appId: {app_id}")
    code = _post(base_url, "requestcode", {
        "appId": app_id,
        "appName": app_name,
        "appVersion": YTM_APP_VERSION
    }, timeout=5).get("code")
    if not code:
        raise AuthError(f"YTM Desktop at {base_url} did not return a code.")
    logging.info(f"Received auth code: {code}")
    return code

def _request_auth_token(base_url, code, app_id):
    """Requests an authentication token using the provided code."""
    logging.info("Requesting auth token. PLEASE CHECK YOUR YTM DESKTOP APP TO APPROVE THIS REQUEST.")
    logging.info("You have 30 seconds to approve in the YTM Desktop App.")
    token = _post(base_url, "request", {"appId": app_id, "code": code}, timeout=35).get("token")
    if not token:
        raise AuthError(f"YTM Desktop at {base_url} did not return a token.")
    logging.info("Successfully received YTM auth token.")
    return token

def _companion_name(base_url, companions):
    """The advertised name of the companion at base_url, or None if unknown."""
    for companion in companions:
        if companion.url == base_url:
            return companion.name
    try:
        address = socket.gethostbyname(urlsplit(base_url).hostname or "")
    except (OSError, UnicodeError):
        return None
    for companion in companions:
        if address in companion.addresses:
            return companion.name
    return None

def save_ytm_token(token, companion_name=None, url=None, not_issuer_url=None):
    """Saves the YTM token, and which computer issued it, to ytm_auth.json.

    url: where the token was issued, when that is not the configured address,
    which is then not_issuer_url.
    """
    if not token:
        logging.warning("No YTM token provided to save.")
        return False

    if not os.path.exists(CONFIG_DIR):
        try:
            os.makedirs(CONFIG_DIR)
            logging.info(f"Created config directory: {CONFIG_DIR}")
        except OSError as e:
            logging.error(f"Could not create config directory {CONFIG_DIR}: {e}")
            return False

    auth_data = {}
    if os.path.exists(YTM_AUTH_CONFIG_PATH):
        try:
            with open(YTM_AUTH_CONFIG_PATH, 'r') as f:
                auth_data = json.load(f)
        except (json.JSONDecodeError, OSError):
            auth_data = {}

    auth_data["YTM_COMPANION_TOKEN"] = token
    # The client offers the token only to the computer that issued it. Details
    # left over from a previous one would send it to the wrong place.
    for key, value in (("YTM_COMPANION_NAME", companion_name),
                       ("YTM_COMPANION_URL", url),
                       ("YTM_NOT_ISSUER_URL", not_issuer_url)):
        auth_data.pop(key, None)
        if value:
            auth_data[key] = value

    try:
        with open(YTM_AUTH_CONFIG_PATH, 'w') as f:
            json.dump(auth_data, f, indent=4)
        logging.info(f"YTM Companion token saved to {YTM_AUTH_CONFIG_PATH}")
        return True
    except Exception as e:
        logging.error(f"Error saving YTM token to {YTM_AUTH_CONFIG_PATH}: {e}")
        return False

def authenticate():
    """Runs the whole flow. Returns a message for the user, or raises AuthError."""
    configured_url = load_ytm_companion_url().rstrip("/")
    companions = ytm_discovery.discover(log=logging.getLogger()) if load_auto_discover() else []
    for companion in companions:
        logging.info(f"Found YTM Desktop '{companion.name}' at {companion.url or 'no reachable address'}")

    app_id_suffix = load_or_create_app_id_suffix()
    app_id = f"{YTM_APP_ID_BASE}-{app_id_suffix}"
    app_name = f"{YTM_APP_NAME_BASE}-{app_id_suffix}"

    # The configured address first, then whatever was found. Asking for a code
    # shows nothing on the other computer, and only one whose owner has just
    # turned authorization on will give one, so that also picks the right
    # computer when there are several.
    urls = [configured_url]
    urls += [c.url for c in companions if c.url and c.url not in urls]
    errors = []
    for url in urls:
        try:
            code = _request_auth_code(url, app_id, app_name)
            break
        except AuthError as e:
            logging.warning(str(e))
            errors.append(str(e))
    else:
        # A computer that answered and refused says more than one that is absent.
        disabled = _AUTH_ERRORS["AUTHORIZATION_DISABLED"]
        raise AuthError(disabled if disabled in errors else errors[0])

    token = _request_auth_token(url, code, app_id)
    name = _companion_name(url, companions)
    moved = (url, configured_url) if url != configured_url else ()
    if not save_ytm_token(token, name, *moved):
        raise AuthError(f"Approved, but the token could not be saved to {YTM_AUTH_CONFIG_PATH}. "
                        "Check the permissions of that file and its folder.")
    if name:
        return f"Connected to YTM Desktop on {name}."
    return (f"Connected to YTM Desktop at {url}. It was not found by name on the network, "
            "so if its address changes you will need to update the Companion server URL.")

def main():
    # The web UI shows "message" from a JSON object on stdout and reads the exit
    # code; the log lines above go to stderr.
    try:
        message = authenticate()
    except AuthError as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        return 1
    print(json.dumps({"status": "success", "message": message}))
    return 0

if __name__ == "__main__":
    sys.exit(main())
