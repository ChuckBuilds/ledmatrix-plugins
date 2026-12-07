"""
Flight Tracker Plugin for LEDMatrix

Real-time aircraft tracking with ADS-B data, map backgrounds, flight plans, and proximity alerts.
Migrated from feature/flight-tracker-manager branch with flattened configuration structure for plugin compatibility.
"""

import dataclasses
import hashlib
import json
import logging
import math
import threading
import time
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

import requests

# Tile fetching happens on the render thread, so these bound how long the
# scroll can freeze on an unreachable tile server.
#
# The timeout was 10s, tried against each of two URLs, for every tile in the
# grid -- profiled on a live rig the loop sat 5.3s in a single getaddrinfo.
# Three seconds is generous for a tile that normally arrives in tens of
# milliseconds, and the cooldown means a server that is down costs one such
# wait every five minutes rather than one per URL per tile.
_TILE_TIMEOUT_SECONDS = 3
_TILE_FAILURE_COOLDOWN = 300.0
# How long the tile prefetch may spend in one update() call. PluginExecutor
# allows an update 30s in total and the aircraft/METAR work needs its share.
_PREFETCH_BUDGET_SECONDS = 10.0
# Same idea as _TILE_FAILURE_COOLDOWN, for the receiver itself. When the
# SkyAware host has gone away, every poll paid the full connect timeout --
# measured on a rig whose adsb-feeder.local had disappeared, that was 22 of the
# 24 hours' ERRORs, one per poll, each 4-5s. That cost is not confined to this
# plugin: the core runs every plugin's update() on a single shared worker
# (src/plugin_system/plugin_manager.py), so a dead host here delays every other
# plugin's refresh behind it. Back off instead, doubling to a five-minute
# ceiling, and drop to DEBUG once the wait stops growing so an extended outage
# costs a handful of lines rather than one per poll forever.
_FETCH_BACKOFF_BASE_SECONDS = 30.0
_FETCH_BACKOFF_MAX_SECONDS = 300.0
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

# Import base plugin class
import sys
# Add parent directory to path to find base plugin
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
from src.plugin_system.base_plugin import BasePlugin

# Live Vegas elements are LEDMatrix 3.8.0; an older core never calls the hooks.
try:
    from src.plugin_system.vegas_elements import VegasElement
except ImportError:
    VegasElement = None

# Import aircraft database
from aircraft_database import AircraftDatabase

# Import extracted utility modules
from utils import (
    haversine_miles, altitude_to_color, categorize_aircraft, is_callsign_worth_fetching,
    fr24_pos_age, is_number, is_real_track, payload_lag, position_age, seen_pos_age,
    source_send_time, FR24_MAX_AGE_SECONDS,
)
from units import format_distance
from fetcher import (create_fetcher, FR24DetailFetcher, FALLBACK_MAX_AGE_SECONDS,
                     _RemoteThrottle, _retry_after_seconds)
from enrichment import create_enrichment_provider
from renderer import FlightRenderer
from data_model import MapSnapshot, TrackedFlight
from metar_fetcher import MetarFetcher

logger = logging.getLogger(__name__)




#: The tile server the plugin ships with; see _tile_source_tag.
DEFAULT_TILE_SERVER = 'https://maps.chuck-builds.com'

#: Map sizes whose projection is kept at once. Rotation and the ticker ask for
#: two; the bound only matters if something keeps asking for new ones.
_MAX_MAP_PROJECTIONS = 8

#: A new poll's correction wider than this (pixels, at the size drawn) is a
#: real change of mind, not jitter: the dot moves at once instead of easing.
_GLIDE_SNAP_PX = 6.0

#: map_glide_hz when the config has none (or nonsense), and its bounds.
_GLIDE_HZ_DEFAULT = 4
_GLIDE_HZ_MIN, _GLIDE_HZ_MAX = 1, 10

#: How long a partial tile composite (tiles still missing) is reused. It is
#: never cached for good, so without this every locked render -- one after
#: each update() while the map glides in the ticker -- repeated the decode
#: and LANCZOS resize of every tile it did have.
_PARTIAL_BG_TTL_SECONDS = 10.0

#: The key of the one live Vegas element this plugin has: the gliding map.
_VEGAS_KEY_MAP = 'map'


class _MapProjection(NamedTuple):
    """Where one snapshot's points land at one size. None is off-screen.

    ``heads`` and ``trails`` are indexed like ``MapSnapshot.aircraft``; a
    trail keeps only its on-screen points, as the drawing always has, and
    ``trail_colors`` holds the colour of each of its segments (the fade), so
    a map redrawn several times a second does not recompute them.
    ``exact`` is each head before truncation to a pixel, on screen or not,
    and ``pixels_per_mile`` the scale: the gliding map moves a head from
    there, so a head carried off-screen can glide back on.
    """
    centre: Optional[Tuple[int, int]]
    heads: Tuple[Optional[Tuple[int, int]], ...]
    trails: Tuple[Tuple[Tuple[int, int], ...], ...]
    exact: Tuple[Tuple[float, float], ...] = ()
    pixels_per_mile: float = 0.0
    trail_colors: Tuple[Tuple[Tuple[int, ...], ...], ...] = ()


class _GlideBackground(NamedTuple):
    """What the last locked Vegas map render drew under the aircraft.

    The lock-free redraw must not read the tile cache (disk, and update() may
    be writing it), so it reuses this: the composite (None for solid black)
    at that size, and the snapshot it was drawn with, whose view it matches.
    """
    width: int
    height: int
    snap: MapSnapshot
    image: Optional[Image.Image]


class _PartialBackground(NamedTuple):
    """A partial tile composite, reused for _PARTIAL_BG_TTL_SECONDS."""
    key: tuple
    made: float
    missing: Tuple[Tuple[int, int], ...]
    zoom: int
    image: Image.Image


class FlightTrackerPlugin(BasePlugin):
    """Flight tracker plugin for LEDMatrix."""

    # Scroll-through views that can be enabled individually via `rotation_views`.
    # 'overhead' is intentionally excluded — it is the live preempt view, driven
    # by proximity alerts rather than the normal rotation.
    _VALID_ROTATION_VIEWS = ('map', 'stats', 'area', 'flight_tracking', 'metar')

    # Maps the framework's per-slot mode name to the internal view rendered by
    # display(). The bare 'flight_tracker' slot is legacy and resolves via the
    # configured `display_mode` instead.
    _GRANULAR_MODES = {
        'flight_tracker_map': 'map',
        'flight_tracker_stats': 'stats',
        'flight_tracker_area': 'area',
        'flight_tracker_flight_tracking': 'flight_tracking',
        'flight_tracker_metar': 'metar',
        'flight_tracker_live': 'overhead',
    }

    def __init__(self, plugin_id: str, config: Dict[str, Any], display_manager, cache_manager, plugin_manager):
        super().__init__(plugin_id, config, display_manager, cache_manager, plugin_manager)
        self.plugin_manager = plugin_manager
        
        # Normalize FlightAware config: copy nested keys to flat so enrichment
        # modules and legacy code paths both work
        self._normalize_flightaware_config(self.config, log=self.logger)

        # Flight tracker configuration
        self.enabled = self.config.get('enabled', False)
        self.update_interval = self.config.get('update_interval', 5)
        self.skyaware_url = self.config.get('skyaware_url', '')

        # FlightAware config (nested under 'flightaware' with flat fallback for backward compat)
        self.flight_plan_enabled = self._fa_config('enabled', False)
        self.flightaware_api_key = self._fa_config('api_key', '')

        # Rate limiting and cost control for FlightAware API
        self.api_call_timestamps = []  # Track API call timestamps for rate limiting
        self.max_api_calls_per_hour = self._fa_config('max_api_calls_per_hour', 25)
        self.cache_ttl_seconds = self._fa_config('cache_ttl_hours', 12) * 3600
        self.min_callsign_length = self._fa_config('min_callsign_length', 4)
        self.daily_api_budget = self._fa_config('daily_api_budget', 60)
        self.api_calls_today = 0
        self.last_reset_date = None
        self.airline_callsign_prefixes = self._fa_config('airline_callsign_prefixes', [
            'AAL', 'UAL', 'DAL', 'SWA', 'JBU', 'ASQ', 'ENY', 'FFT', 'NKS', 'F9', 'G4', 'B6', 'WN', 'AA', 'UA', 'DL'
        ])
        
        # Location configuration
        self.center_lat = self.config.get('center_latitude', 27.9506)
        self.center_lon = self.config.get('center_longitude', -82.4572)
        self.map_radius_miles = self.config.get('map_radius_miles', 10)  # Reduced from 50 to 10 miles for better visibility
        self.zoom_factor = self.config.get('zoom_factor', 1.0)  # Zoom factor to use more of the display
        
        # Map background configuration
        self.map_bg_config = self.config.get('map_background', {})
        self.map_bg_enabled = self.map_bg_config.get('enabled', True)
        self.tile_provider = self.map_bg_config.get('tile_provider', 'carto_dark')
        self.tile_size = self.map_bg_config.get('tile_size', 256)
        # Cache tiles for 1 year by default - map tiles don't change frequently
        self.cache_ttl_hours = self.map_bg_config.get('cache_ttl_hours', 8760)
        self.fade_intensity = self.map_bg_config.get('fade_intensity', 0.4)
        self.map_brightness = self.map_bg_config.get('brightness', 1.0)
        self.map_contrast = self.map_bg_config.get('contrast', 1.0)
        self.map_saturation = self.map_bg_config.get('saturation', 1.0)
        self.disable_on_cache_error = self.map_bg_config.get('disable_on_cache_error', False)
        
        # Custom tile server URL (for self-hosted OSM servers). The default
        # mirrors config_schema.json; an explicit empty string selects
        # tile_provider instead.
        self.custom_tile_server = self.map_bg_config.get('custom_tile_server', DEFAULT_TILE_SERVER)
        
        # Log tile server configuration
        if self.custom_tile_server:
            self.logger.info(f"[Flight Tracker] Configured to use custom tile server: {self.custom_tile_server}")
        else:
            self.logger.info(f"[Flight Tracker] Configured to use tile provider: {self.tile_provider}")
        
        # Log map appearance settings
        self.logger.info(f"[Flight Tracker] Map appearance - Brightness: {self.map_brightness}, Contrast: {self.map_contrast}, Saturation: {self.map_saturation}, Fade: {self.fade_intensity}")
        
        # Track cache errors
        self.cache_error_count = 0
        self.max_cache_errors = 5  # Disable after 5 consecutive cache errors
        
        # Map tile cache directory - use the same cache system as the rest of the project
        cache_dir = cache_manager.cache_dir
        if cache_dir:
            self.tile_cache_dir = Path(cache_dir) / 'map_tiles'
            try:
                self.tile_cache_dir.mkdir(parents=True, exist_ok=True)
                # Test write access
                test_file = self.tile_cache_dir / '.writetest'
                test_file.write_text('test')
                test_file.unlink()
                self.logger.info(f"[Flight Tracker] Using map tile cache directory: {self.tile_cache_dir}")
            except (PermissionError, OSError) as e:
                self.logger.warning(f"[Flight Tracker] Could not use map tile cache directory {self.tile_cache_dir}: {e}")
                # Fallback to a temporary directory
                import tempfile
                self.tile_cache_dir = Path(tempfile.gettempdir()) / 'ledmatrix_map_tiles'
                self.tile_cache_dir.mkdir(parents=True, exist_ok=True)
                self.logger.info(f"[Flight Tracker] Using temporary map tile cache: {self.tile_cache_dir}")
        else:
            # No cache directory available, use temporary
            import tempfile
            self.tile_cache_dir = Path(tempfile.gettempdir()) / 'ledmatrix_map_tiles'
            self.tile_cache_dir.mkdir(parents=True, exist_ok=True)
            self.logger.info(f"[Flight Tracker] Using temporary map tile cache: {self.tile_cache_dir}")
        
        # Cached map backgrounds, keyed by the display size they were rendered
        # for. Vegas narrows the display manager while requesting content, so
        # the ticker and the rotation ask for the same map at different widths;
        # a single slot would hand one of them the other's size.
        self.cached_map_bgs = {}
        self.last_map_center = None
        self.last_map_zoom = None
        self.cached_pixels_per_mile = None  # Actual scale of the cached map
        # A partial composite, briefly reused (_PartialBackground), and the
        # background the last locked Vegas map render used (_GlideBackground).
        self._partial_map_bg: Optional[_PartialBackground] = None
        self._glide_bg: Optional[_GlideBackground] = None

        # Display configuration — read dynamically via properties so any matrix
        # resize is picked up without restarting the plugin.
        self._display_manager_ref = display_manager
        self.show_trails = self.config.get('show_trails', True)
        self.trail_length = self.config.get('trail_length', 10)
        # Vegas: carry the map's aircraft on between polls (live elements).
        self.map_glide = self.config.get('map_glide', True)
        self.map_glide_hz = self._glide_hz(self.config.get('map_glide_hz', _GLIDE_HZ_DEFAULT))

        # Logging rate limiting for bounds warnings
        self.bounds_warning_cache = {}
        self.bounds_warning_interval = 30  # Only log each unique coordinate once every 30 seconds
        self._bounds_warning_pruned_at = 0.0
        
        # Altitude color configuration - matches the gradient from the image
        # This uses the standard aviation altitude color scale
        self.altitude_colors = {
            '0': [255, 100, 0],       # Deep orange-red (ground level)
            '500': [255, 120, 0],     # Slightly lighter orange-red
            '1000': [255, 140, 0],    # Distinct orange
            '2000': [255, 200, 0],    # Bright orange-yellow
            '4000': [255, 255, 0],    # Clear yellow
            '6000': [200, 255, 0],    # Yellowish-green
            '8000': [0, 255, 0],      # Vibrant green
            '10000': [0, 200, 150],   # Bright teal (bluish-green)
            '20000': [0, 150, 255],   # Clear bright blue
            '30000': [0, 0, 200],     # Deep royal blue
            '40000': [150, 0, 200],   # Vibrant purple
            '45000': [200, 0, 150]    # Distinct magenta/purple
        }
        
        
        # Proximity alert configuration
        self.proximity_config = self.config.get('proximity_alert', {})
        self.proximity_enabled = self.proximity_config.get('enabled', True)
        self.proximity_distance_miles = self.proximity_config.get('distance_miles', 0.1)
        # Hard cap on how long a single overhead flight holds the screen, measured
        # from when it was locked on (not refreshed while it dwells in the radius).
        self.proximity_duration = self.proximity_config.get('duration_seconds', 30)
        # After a flight's window ends, suppress the preempt for this long so the
        # normal rotation (weather/clock/sports) is guaranteed screen time.
        self.proximity_cooldown = self.proximity_config.get('cooldown_seconds', 30)
        # Opt-in: when True, an aircraft entering the proximity radius preempts
        # the normal rotation to show the overhead view (the 'flight_tracker_live'
        # slot). Defaults False so existing installs are unaffected.
        self.live_priority_enabled = self.config.get('live_priority', False)
        # Faster fetch cadence while a flight is locked on, so altitude/distance
        # update smoothly during the overhead window. The ADS-B source is ~1Hz, so
        # this is safe; idle fetches stay at update_interval.
        self.live_update_interval = self.config.get('live_update_interval', 5)
        
        # Last good SkyAware payload, held in memory rather than on disk.
        # It exists only to cover a failed poll, and the reader is this same
        # process a few seconds later -- persisting it bought nothing and cost
        # 55KB of SD-card writes every update_interval (~928 MB/day at the
        # default 5s). See _fetch_aircraft_data.
        self._last_raw_payload = None
        self._last_raw_payload_at = 0.0
        # Its receipt as time.monotonic(), and how long it had sat between its
        # own `now` and being sent (see payload_lag): a fallback's positions
        # are as old as that receipt, not as old as the poll that reuses it.
        self._last_raw_payload_mono = 0.0
        self._last_raw_payload_lag = 0.0

        # Consecutive SkyAware fetch failures, and the time before which we do
        # not try again. See _FETCH_BACKOFF_BASE_SECONDS.
        self._fetch_failures = 0
        self._fetch_retry_after = 0.0

        # Set when a tile fetch fails; until it passes, tiles come from cache
        # only. Tile fetching runs on the render thread -- get_vegas_content()
        # composites the map inline -- so an unreachable tile server froze the
        # scroll for as long as it took to give up. Profiled on a live rig:
        # 5.3s stuck in a single getaddrinfo, and the loop below pays that per
        # URL per tile, across a whole grid of them.
        self._tile_network_blocked_until = 0.0
        # Tiles the render path asked for and could not serve from cache.
        # Drained by the prefetch on the update worker. Bounded, because a
        # map that keeps moving would otherwise grow this without limit.
        self._tiles_wanted: set = set()
        self._tiles_wanted_lock = threading.Lock()

        # Runtime data
        self.aircraft_data = {}  # ICAO -> aircraft dict (within map_radius_miles)
        self.all_aircraft_data = {}  # ICAO -> aircraft dict (all with position, for stats)
        self.aircraft_trails = {}  # ICAO -> list of (lat, lon, timestamp) tuples
        self.last_update = 0
        self.last_fetch = 0

        # What the map draws, frozen (data_model.MapSnapshot). update() swaps
        # in a new one with a single store; the map renders from it alone,
        # because update() edits the two dicts above in place and the map can
        # be drawn from another thread meanwhile. The lock only serialises
        # publishers (update() and on_config_change()); readers never take it.
        self._map_snapshot: Optional[MapSnapshot] = None
        self._map_snapshot_lock = threading.Lock()
        # (width, height) -> (snapshot, _MapProjection); see _map_projection.
        self._map_projection_cache: Dict[Tuple[int, int], Tuple[MapSnapshot, _MapProjection]] = {}
        
        # Cost monitoring
        self.monthly_api_calls = 0
        self.cost_per_call = 0.005  # $0.005 per call based on your data
        self.monthly_budget = 10.0  # $10 monthly budget
        self.budget_warning_threshold = 0.8  # Warn at 80% of budget
        
        # Background service for flight plan data
        bg_svc = self._fa_config('background_service', {})
        self.background_service_enabled = bg_svc.get('enabled', True)
        self.background_fetch_interval = bg_svc.get('fetch_interval_hours', 4) * 3600
        self.last_background_fetch = 0
        self.pending_flight_plans = set()  # Callsigns to fetch in background
        self.max_background_calls_per_run = bg_svc.get('max_calls_per_run', 10)
        
        # FR24 data source configuration
        self.data_source = self.config.get('data_source', 'skyaware')
        self.fr24_enrichment = self.config.get('fr24_enrichment', True)
        self.fr24_enrichment_interval = self.config.get('fr24_enrichment_interval', 60)
        self.last_fr24_enrichment = 0

        # Visibility tracking — set by display(), used to gate enrichment API calls and log verbosity
        self._last_displayed_time: float = 0.0
        self._display_idle_threshold: float = 30.0
        # The same for the Vegas ticker, which never calls display(): set when
        # it asks for this plugin's content. See _is_visible().
        self._vegas_seen_at: float = 0.0
        # Cache of FR24 data keyed by ICAO hex (for enrichment mode)
        self.fr24_enrichment_cache: Dict[str, Dict] = {}
        # Cache of FR24 detail data keyed by FR24 flight ID (for airline name / timing)
        self.fr24_detail_cache: Dict[str, Dict] = {}
        self.fr24_detail_cache_ttl = 12 * 3600  # 12 hours
        # Pending FR24 detail fetches keyed by FR24 flight ID -> icao
        self.pending_fr24_details: Dict[str, str] = {}
        # Paces the clickhandler lookups and pauses them when FR24 answers 429.
        # Without it every refused lookup was retried on the next cycle, three
        # at a time, and each refusal logged its own warning.
        self._fr24_detail_throttle = _RemoteThrottle("FR24 detail", min_interval=1.0)

        # FR24 headers — use gzip only to avoid needing the Brotli package
        self._fr24_headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 6.1) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.88 Safari/537.36",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Origin": "https://www.flightradar24.com",
            "Referer": "https://www.flightradar24.com/",
        }

        # Create data source fetcher (delegates to fetcher.py)
        self._fetcher = create_fetcher(self.config, cache_manager)
        # FR24 detail fetcher for enrichment (airline names, timing)
        self._fr24_detail_fetcher = FR24DetailFetcher(cache_ttl=self.fr24_detail_cache_ttl)
        # Route enrichment provider (OpenSky free, FlightAware paid optional)
        self._enrichment = create_enrichment_provider(self.config, cache_manager)

        # Flight records (all-time closest/farthest)
        self.flight_records_enabled = self.config.get('flight_records', {}).get('enabled', True)
        self._closest_record: Optional[Dict] = None
        self._farthest_record: Optional[Dict] = None
        records_cache_dir = Path(cache_manager.cache_dir) if cache_manager.cache_dir else Path.home() / '.cache' / 'ledmatrix'
        self._flight_records_path = records_cache_dir / 'flight_records.json'
        if self.flight_records_enabled:
            self._load_flight_records()

        # Display mode configuration
        self.display_mode = self.config.get('display_mode', 'auto')  # 'map', 'overhead', 'stats', 'area', 'flight_tracking', or 'auto'

        # Stats display variables (for stats mode)
        self.current_stat = 0
        self.last_stat_change = 0
        self.stat_duration = 10  # Show each stat for 10 seconds

        # Proximity alert / overhead live-priority state machine (IDLE -> LOCKED ->
        # COOLDOWN). When a plane enters the radius we lock onto that specific ICAO
        # and show it for proximity_duration, then enter a cooldown before any other
        # flight can preempt again.
        self._lock_icao = None          # ICAO of the flight currently locked on
        self._lock_start = 0.0          # time the lock was acquired
        self._lock_aircraft = None      # last-known data for the locked flight
        self._cooldown_until = 0.0      # preempt suppressed until this time
        # Set transiently while rendering the live overhead slot so _display_overhead
        # shows the locked aircraft rather than the current closest.
        self._active_overhead_aircraft = None

        # Fonts
        self.fonts = self._load_fonts()

        # New display mode configuration (FR-01, FR-02, FR-05)
        self.units_system = self.config.get('units', 'imperial')
        self.max_aircraft = self.config.get('max_aircraft', 5)
        self.min_altitude_ft = self.config.get('min_altitude_ft', 0)
        self.max_altitude_ft = self.config.get('max_altitude_ft', 0)
        self.aircraft_categories = self.config.get('aircraft_categories', [])
        self.tracked_flights_cfg = self.config.get('tracked_flights', [])
        self.anchor_airport = self.config.get('anchor_airport', '')
        self.route_cache_ttl = self.config.get('route_cache_ttl', 300)
        self.tracked_flight_data: Dict[str, TrackedFlight] = {}
        self._area_page = 0
        self._area_last_page_change = 0.0
        self._auto_mode_index = 0
        self._auto_mode_last_change = 0.0
        self._auto_rotate_interval = 10.0  # seconds per mode in auto rotation
        self._tracking_index = 0
        self._tracking_last_change = 0.0
        self._last_tracked_update = 0.0

        # Create renderer for new display modes
        self._renderer = FlightRenderer(display_manager, self.fonts, self.config)

        # Airport weather (METAR/TAF/PIREP/SIGMET) — optional add-on. Runtime data
        # and page-rotation state (persisted across config changes); the config and
        # fetcher are (re)built by _apply_metar_config().
        self._metar_data: Dict[str, Dict] = {}   # ICAO -> normalized weather dict
        self._pirep_data: Dict[str, list] = {}   # ICAO -> list of pilot reports
        self._sigmet_data: list = []             # active SIGMET/AIRMET advisories
        self._metar_work: list = []              # queued fetch steps (spread across cycles)
        self._last_metar_fetch = 0.0
        self._metar_page = 0
        self._last_metar_page_change = 0.0
        # Guard construction: a bad METAR config must only disable the weather
        # feature, never abort the whole plugin (mirrors on_config_change()).
        try:
            self._apply_metar_config()
        except Exception:
            self.logger.error("[Flight Tracker] METAR init failed; disabling weather feature",
                               exc_info=True)
            self._disable_metar()

        # Initialize offline aircraft database (lazy-loaded on first use for faster startup)
        self.use_offline_db = self.config.get('use_offline_database', True)
        self.offline_db_auto_update = self.config.get('offline_database_auto_update', True)
        self.offline_db_update_interval_days = self.config.get('offline_database_update_interval_days', 30)
        self.aircraft_db = None
        self.aircraft_db_loaded = False  # Track if we've attempted to load the DB
        self.aircraft_db_cache_dir = cache_manager.cache_dir if cache_manager.cache_dir else Path.home() / '.cache' / 'ledmatrix'
        self.logger.debug("[Flight Tracker] Aircraft database will be lazy-loaded on first use")
        
        self.logger.info(f"[Flight Tracker] Initialized with center: ({self.center_lat}, {self.center_lon}), radius: {self.map_radius_miles}mi")
        if self.data_source == 'flightradar24':
            self.logger.info(f"[Flight Tracker] Display: {self.display_width}x{self.display_height}, Data source: FlightRadar24")
        else:
            self.logger.info(f"[Flight Tracker] Display: {self.display_width}x{self.display_height}, Data source: SkyAware ({self.skyaware_url}), FR24 enrichment: {self.fr24_enrichment}")

        # Rotation slots exposed to the framework. The core prefers this over the
        # manifest's display_modes, giving us per-view rotation + the live slot.
        self.modes = self._get_available_modes()
        self.logger.info(f"[Flight Tracker] Rotation modes: {self.modes}")

        # An empty sky, published now: the first frame can come before the
        # first update(), and must not have to read the dicts it is filling.
        self._publish_map_snapshot()

    def on_config_change(self, new_config: Dict[str, Any]) -> None:
        """Apply config edits live, without restarting the display.

        Re-derives every config-driven setting, rebuilds the components that
        capture config at construction (data-source fetcher, route enrichment,
        renderer) and the rotation mode list, and invalidates the cached map
        background so a new center/radius/zoom redraws. Runtime state — tracked
        aircraft, trails, API counters, records, the proximity state machine —
        is left untouched.
        """
        self.config = new_config or {}
        self._normalize_flightaware_config(self.config, log=self.logger)

        self.enabled = self.config.get('enabled', getattr(self, 'enabled', False))
        self.update_interval = self.config.get('update_interval', 5)
        self.skyaware_url = self.config.get('skyaware_url', '')

        # FlightAware
        self.flight_plan_enabled = self._fa_config('enabled', False)
        self.flightaware_api_key = self._fa_config('api_key', '')
        self.max_api_calls_per_hour = self._fa_config('max_api_calls_per_hour', 25)
        self.cache_ttl_seconds = self._fa_config('cache_ttl_hours', 12) * 3600
        self.min_callsign_length = self._fa_config('min_callsign_length', 4)
        self.daily_api_budget = self._fa_config('daily_api_budget', 60)
        self.airline_callsign_prefixes = self._fa_config('airline_callsign_prefixes', [
            'AAL', 'UAL', 'DAL', 'SWA', 'JBU', 'ASQ', 'ENY', 'FFT', 'NKS', 'F9', 'G4', 'B6', 'WN', 'AA', 'UA', 'DL'
        ])

        # Location
        self.center_lat = self.config.get('center_latitude', 27.9506)
        self.center_lon = self.config.get('center_longitude', -82.4572)
        self.map_radius_miles = self.config.get('map_radius_miles', 10)
        self.zoom_factor = self.config.get('zoom_factor', 1.0)

        # Map background
        self.map_bg_config = self.config.get('map_background', {})
        self.map_bg_enabled = self.map_bg_config.get('enabled', True)
        self.tile_provider = self.map_bg_config.get('tile_provider', 'carto_dark')
        self.tile_size = self.map_bg_config.get('tile_size', 256)
        self.cache_ttl_hours = self.map_bg_config.get('cache_ttl_hours', 8760)
        self.fade_intensity = self.map_bg_config.get('fade_intensity', 0.4)
        self.map_brightness = self.map_bg_config.get('brightness', 1.0)
        self.map_contrast = self.map_bg_config.get('contrast', 1.0)
        self.map_saturation = self.map_bg_config.get('saturation', 1.0)
        self.disable_on_cache_error = self.map_bg_config.get('disable_on_cache_error', False)
        self.custom_tile_server = self.map_bg_config.get('custom_tile_server', DEFAULT_TILE_SERVER)

        # Trails
        self.show_trails = self.config.get('show_trails', True)
        self.trail_length = self.config.get('trail_length', 10)

        # Vegas map glide
        self.map_glide = self.config.get('map_glide', True)
        self.map_glide_hz = self._glide_hz(self.config.get('map_glide_hz', _GLIDE_HZ_DEFAULT))

        # Proximity alert / overhead live-priority
        self.proximity_config = self.config.get('proximity_alert', {})
        self.proximity_enabled = self.proximity_config.get('enabled', True)
        self.proximity_distance_miles = self.proximity_config.get('distance_miles', 0.1)
        self.proximity_duration = self.proximity_config.get('duration_seconds', 30)
        self.proximity_cooldown = self.proximity_config.get('cooldown_seconds', 30)
        self.live_priority_enabled = self.config.get('live_priority', False)
        self.live_update_interval = self.config.get('live_update_interval', 5)

        # Background service for flight plan data
        bg_svc = self._fa_config('background_service', {})
        self.background_service_enabled = bg_svc.get('enabled', True)
        self.background_fetch_interval = bg_svc.get('fetch_interval_hours', 4) * 3600
        self.max_background_calls_per_run = bg_svc.get('max_calls_per_run', 10)

        # Data source / enrichment
        self.data_source = self.config.get('data_source', 'skyaware')
        self.fr24_enrichment = self.config.get('fr24_enrichment', True)
        self.fr24_enrichment_interval = self.config.get('fr24_enrichment_interval', 60)

        # Display / filtering
        self.display_mode = self.config.get('display_mode', 'auto')
        self.units_system = self.config.get('units', 'imperial')
        self.max_aircraft = self.config.get('max_aircraft', 5)
        self.min_altitude_ft = self.config.get('min_altitude_ft', 0)
        self.max_altitude_ft = self.config.get('max_altitude_ft', 0)
        self.aircraft_categories = self.config.get('aircraft_categories', [])
        self.tracked_flights_cfg = self.config.get('tracked_flights', [])
        # Drop runtime tracking state for identifiers no longer in config --
        # otherwise a flight removed from tracked_flights keeps showing up
        # (frozen at its last-known state) until a full restart.
        _tracked_idents = set(self.tracked_flights_cfg)
        for _stale_ident in [k for k in self.tracked_flight_data if k not in _tracked_idents]:
            del self.tracked_flight_data[_stale_ident]
        self.anchor_airport = self.config.get('anchor_airport', '')
        self.route_cache_ttl = self.config.get('route_cache_ttl', 300)

        # Offline aircraft database
        self.use_offline_db = self.config.get('use_offline_database', True)
        self.offline_db_auto_update = self.config.get('offline_database_auto_update', True)
        self.offline_db_update_interval_days = self.config.get('offline_database_update_interval_days', 30)

        # Start loading records if they were just enabled.
        was_records_enabled = getattr(self, 'flight_records_enabled', False)
        self.flight_records_enabled = self.config.get('flight_records', {}).get('enabled', True)
        if self.flight_records_enabled and not was_records_enabled:
            try:
                self._load_flight_records()
            except Exception as e:
                self.logger.warning(f"[Flight Tracker] Could not load flight records on config change: {e}")

        # Rebuild components that captured the config at construction so the new
        # data source / enrichment / renderer config takes effect immediately.
        try:
            self._fetcher = create_fetcher(self.config, self.cache_manager)
            self._enrichment = create_enrichment_provider(self.config, self.cache_manager)
            self._renderer = FlightRenderer(self.display_manager, self.fonts, self.config)
        except Exception as e:
            self.logger.error(f"[Flight Tracker] Error rebuilding components on config change: {e}", exc_info=True)

        # Guarded separately so a bad METAR config only disables the weather feature.
        try:
            self._apply_metar_config()
        except Exception:
            self.logger.error("[Flight Tracker] METAR config reload failed; disabling weather feature",
                               exc_info=True)
            self._disable_metar()

        # Invalidate the cached map backgrounds so center/radius/zoom/appearance
        # changes are re-tiled on the next render.
        self.cached_map_bgs = {}
        self.last_map_center = None
        self.last_map_zoom = None
        self.cached_pixels_per_mile = None
        # Likewise the partial composite, and the background the lock-free
        # Vegas redraw reuses: it returns nothing until a locked render has
        # drawn the map with the new settings.
        self._partial_map_bg = None
        self._glide_bg = None

        # Centre, radius, zoom and show_trails are drawn from the snapshot, and
        # this is the one path that changes them outside update().
        self._publish_map_snapshot(geometry_only=True)

        # Rebuild the rotation slots in case enabled views changed.
        self.modes = self._get_available_modes()
        self.logger.info(
            f"[Flight Tracker] Config updated live - source={self.data_source}, "
            f"center=({self.center_lat}, {self.center_lon}), radius={self.map_radius_miles}mi, "
            f"modes={self.modes}"
        )

        # A map already in the Vegas ticker is redrawn with the new settings now
        # rather than at the next update(). Core 3.8.0; guarded for older ones.
        notify = getattr(self, 'notify_vegas_data_changed', None)
        if callable(notify):
            try:
                notify()
            except Exception as e:  # pylint: disable=broad-except
                self.logger.debug("[Flight Tracker] notify_vegas_data_changed failed: %s", e)

    @staticmethod
    def _glide_hz(value) -> float:
        """map_glide_hz within the schema's range; anything unusable is the default."""
        if not is_number(value):
            return _GLIDE_HZ_DEFAULT
        return min(max(value, _GLIDE_HZ_MIN), _GLIDE_HZ_MAX)

    def _apply_metar_config(self) -> None:
        """Read the optional ``metar`` (airport weather) config block and (re)build
        the AWC weather fetcher. Shared by ``__init__`` and ``on_config_change`` so
        edits take effect live. Runtime weather data / page state is left untouched.
        """
        m = self.config.get('metar', {}) or {}
        self.metar_enabled = bool(m.get('enabled', False))
        self.metar_airports = self._resolve_metar_airports(m.get('airports', []) or [])
        self.metar_show_taf = bool(m.get('show_taf', True))
        self.metar_show_raw = bool(m.get('show_raw', True))
        self.metar_show_pirep = bool(m.get('show_pirep', False))
        self.metar_show_sigmet = bool(m.get('show_sigmet', False))
        try:
            self.metar_pirep_distance_nm = int(m.get('pirep_distance_nm', 200))
        except (TypeError, ValueError):
            self.metar_pirep_distance_nm = 200
        try:
            self.metar_update_interval = max(60, int(m.get('update_interval_minutes', 10)) * 60)
        except (TypeError, ValueError):
            self.metar_update_interval = 600
        try:
            self.metar_page_duration = max(3, int(m.get('page_duration_seconds', 8)))
        except (TypeError, ValueError):
            self.metar_page_duration = 8
        self._metar_fetcher = MetarFetcher(self.config, self.cache_manager)

    def _disable_metar(self) -> None:
        """Set the weather feature to safe, disabled defaults so the rest of the
        plugin keeps running when METAR config/fetcher setup fails."""
        self.metar_enabled = False
        self.metar_airports = []
        self.metar_show_taf = False
        self.metar_show_raw = False
        self.metar_show_pirep = False
        self.metar_show_sigmet = False
        self.metar_pirep_distance_nm = 200
        self.metar_update_interval = 600
        self.metar_page_duration = 8
        self._metar_fetcher = None
        self._metar_work = []

    def _resolve_metar_airports(self, codes) -> list:
        """Normalize user-entered airport codes to uppercase ICAO, validated against
        the bundled airport database. IATA codes are converted to ICAO. A 4-letter
        code not in the bundled DB is assumed to be an ICAO and passed through to the
        AWC API; anything else unknown is dropped with a warning. De-duplicated,
        order preserved."""
        from static_data import airports as _airports
        resolved, seen = [], set()
        for c in codes or []:
            code = str(c or "").strip().upper()
            if not code:
                continue
            ap = _airports.by_icao(code) or _airports.by_iata(code)
            if ap and ap.get("icao"):
                icao = ap["icao"].upper()
            elif len(code) == 4 and code.isalpha():
                icao = code  # ICAO not in the bundled DB — let AWC decide
            else:
                self.logger.warning(
                    f"[Flight Tracker] Unknown METAR airport code '{code}', skipping")
                continue
            if icao not in seen:
                seen.add(icao)
                resolved.append(icao)
        return resolved

    @property
    def display_width(self) -> int:
        """Width to render at: the panel, or the slice Vegas asked for.

        Vegas requests a narrower render so a layout built for the full panel
        does not read as sparse in the ticker. It normally delivers that by
        narrowing the shared canvas for the duration of the call, which this
        property picks up for free through matrix.width -- but it cannot narrow
        the canvas in offscreen mode, where it only sets the hint. Reading the
        hint covers both paths.

        Without this the map was composed at the full panel width and then
        cropped by the adapter: on one rig, of twelve narrow requests only
        three were honoured and nine rendered full width. The composite cache
        below is already keyed by size and expects both widths, so honouring
        the request adds an entry rather than thrashing.
        """
        hint = getattr(self, "get_vegas_render_width", None)
        if callable(hint):
            try:
                requested = int(hint())
                if requested > 0:
                    return requested
            except (TypeError, ValueError):
                pass
        return self._display_manager_ref.matrix.width

    @property
    def display_height(self) -> int:
        return self._display_manager_ref.matrix.height

    def _load_fonts(self) -> Dict[str, Any]:
        """Load fonts for text rendering with mixed approach: PressStart2P for titles, 4x6 for data."""
        fonts = {}
        
        # Try multiple font path locations (plugin context vs main project context)
        font_paths = [
            'assets/fonts',  # Main project context
            '../assets/fonts',  # Plugin context (relative to plugin directory)
            '../../assets/fonts',  # Plugin submodule context
        ]
        
        def find_font_path(filename):
            """Find font file in available paths."""
            for base_path in font_paths:
                font_path = os.path.join(base_path, filename)
                if os.path.exists(font_path):
                    return font_path
            return None
        
        # Both faces are pixel fonts and rasterise cleanly only at whole
        # multiples of their design grid -- PressStart2P at 8, 4x6-font at 7.
        # Off the grid FreeType fakes the in-between stroke widths, and under
        # the 1-bit rendering this plugin draws with, the mono rasteriser then
        # drops a column from every glyph. The sizes below are the crisp rungs
        # crisp_size() would pick (see football-scoreboard's _FONT_PIXEL_GRID).
        #
        # Between 5px and 12px there are only two crisp sizes in the whole
        # palette -- 4x6 at 7 and PressStart2P at 8 -- so the small/medium
        # rungs coincide. That is not a lost hierarchy: of the old 6/8/10 and
        # 8/10/12 ladders only the 8s were ever crisp, so the tiers differed
        # by blur as much as by size. A real re-tier on tall panels wants
        # layout work, not just a font size.
        try:
            # Load PressStart2P for titles (larger, more readable for headers)
            press_start_path = find_font_path('PressStart2P-Regular.ttf')
            if press_start_path:
                if self.display_height >= 64:
                    fonts['title_small'] = ImageFont.truetype(press_start_path, 8)
                    fonts['title_medium'] = ImageFont.truetype(press_start_path, 8)
                    fonts['title_large'] = ImageFont.truetype(press_start_path, 16)
                else:
                    fonts['title_small'] = ImageFont.truetype(press_start_path, 8)
                    fonts['title_medium'] = ImageFont.truetype(press_start_path, 8)
                    fonts['title_large'] = ImageFont.truetype(press_start_path, 8)
            else:
                raise FileNotFoundError("PressStart2P-Regular.ttf not found")
            
            # Load 4x6 for data (smaller, more compact for detailed info)
            font_4x6_path = find_font_path('4x6-font.ttf')
            if font_4x6_path:
                if self.display_height >= 64:
                    fonts['data_small'] = ImageFont.truetype(font_4x6_path, 7)
                    fonts['data_medium'] = ImageFont.truetype(font_4x6_path, 7)
                    fonts['data_large'] = ImageFont.truetype(font_4x6_path, 14)
                else:
                    fonts['data_small'] = ImageFont.truetype(font_4x6_path, 7)
                    fonts['data_medium'] = ImageFont.truetype(font_4x6_path, 7)
                    fonts['data_large'] = ImageFont.truetype(font_4x6_path, 7)
            
            # Legacy aliases for backward compatibility
            fonts['small'] = fonts['data_small']
            fonts['medium'] = fonts['data_medium'] 
            fonts['large'] = fonts['data_large']
            
            self.logger.info("[Flight Tracker] Successfully loaded mixed fonts: PressStart2P for titles, 4x6 for data")
        except Exception as e:
            self.logger.warning(f"[Flight Tracker] Failed to load mixed fonts: {e}, using PressStart2P fallback")
            try:
                # Fallback to PressStart2P for everything
                press_start_path = find_font_path('PressStart2P-Regular.ttf')
                if press_start_path:
                    if self.display_height >= 64:
                        fonts['title_small'] = ImageFont.truetype(press_start_path, 8)
                        fonts['title_medium'] = ImageFont.truetype(press_start_path, 8)
                        fonts['title_large'] = ImageFont.truetype(press_start_path, 16)
                        fonts['data_small'] = ImageFont.truetype(press_start_path, 8)
                        fonts['data_medium'] = ImageFont.truetype(press_start_path, 8)
                        fonts['data_large'] = ImageFont.truetype(press_start_path, 8)
                    else:
                        fonts['title_small'] = ImageFont.truetype(press_start_path, 8)
                        fonts['title_medium'] = ImageFont.truetype(press_start_path, 8)
                        fonts['title_large'] = ImageFont.truetype(press_start_path, 8)
                        fonts['data_small'] = ImageFont.truetype(press_start_path, 8)
                        fonts['data_medium'] = ImageFont.truetype(press_start_path, 8)
                        fonts['data_large'] = ImageFont.truetype(press_start_path, 8)
                    
                    # Legacy aliases
                    fonts['small'] = fonts['data_small']
                    fonts['medium'] = fonts['data_medium']
                    fonts['large'] = fonts['data_large']
                    
                    self.logger.info("[Flight Tracker] Using PressStart2P fallback for all fonts")
                else:
                    raise FileNotFoundError("No fonts found")
            except Exception as e2:
                self.logger.warning(f"[Flight Tracker] All custom fonts failed: {e2}, using default")
                fonts['title_small'] = ImageFont.load_default()
                fonts['title_medium'] = ImageFont.load_default()
                fonts['title_large'] = ImageFont.load_default()
                fonts['data_small'] = ImageFont.load_default()
                fonts['data_medium'] = ImageFont.load_default()
                fonts['data_large'] = ImageFont.load_default()
                fonts['small'] = ImageFont.load_default()
                fonts['medium'] = ImageFont.load_default()
                fonts['large'] = ImageFont.load_default()
        return fonts

    def _draw_text_with_outline(self, draw, text, position, font, fill=(255, 255, 255), outline_color=(0, 0, 0)):
        """Draw text with a black outline for better readability."""
        x, y = position
        # Draw outline
        for dx, dy in [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]:
            draw.text((x + dx, y + dy), text, font=font, fill=outline_color)
        # Draw text
        draw.text((x, y), text, font=font, fill=fill)
    
    def _draw_text_pixel_perfect(self, draw, text, position, font, fill=(255, 255, 255)):
        """Draw text without outline for pixel-perfect rendering, especially for 4x6 font."""
        x, y = position
        draw.text((x, y), text, font=font, fill=fill)
    
    def _draw_text_smart(self, draw, text, position, font, fill=(255, 255, 255), outline_color=(0, 0, 0), use_outline=True):
        """Smart text drawing - uses outline for titles, pixel-perfect for data fonts."""
        # Check if this is a 4x6 font (data font) - use pixel-perfect rendering
        font_name = str(font).lower() if hasattr(font, '__str__') else ''
        is_4x6_font = '4x6' in font_name or 'data_' in str(font)
        
        if is_4x6_font and not use_outline:
            # Use pixel-perfect rendering for 4x6 data fonts
            self._draw_text_pixel_perfect(draw, text, position, font, fill)
        else:
            # Use outlined rendering for titles and when explicitly requested
            self._draw_text_with_outline(draw, text, position, font, fill, outline_color)
    
    def _draw_airplane_icon(
        self,
        draw: ImageDraw.Draw,
        x: int,
        y: int,
        color: Tuple[int, int, int] = (200, 200, 200),
    ) -> None:
        """Draw a simple airplane icon at the specified position with black outline.

        Args:
            draw: ImageDraw object to draw on
            x: X coordinate for the icon's top-left corner
            y: Y coordinate for the icon's top-left corner
            color: RGB color tuple for the icon
        """
        # Simple 5x5 pixel airplane icon
        # Format: (relative_x, relative_y)
        airplane_pixels = [
            (2, 0),  # Nose
            (2, 1),  # Body
            (0, 2), (1, 2), (2, 2), (3, 2), (4, 2),  # Wings
            (2, 3),  # Body
            (1, 4), (2, 4), (3, 4),  # Tail
        ]

        airplane_set = set(airplane_pixels)

        # Draw black outline (all pixels adjacent to airplane pixels)
        outline_pixels = set()
        for px, py in airplane_pixels:
            # Check all 8 surrounding pixels
            for dx in [-1, 0, 1]:
                for dy in [-1, 0, 1]:
                    if dx == 0 and dy == 0:
                        continue  # Skip the center pixel
                    neighbor = (px + dx, py + dy)
                    if neighbor not in airplane_set:
                        outline_pixels.add(neighbor)

        # Draw outline first
        for px, py in outline_pixels:
            draw.point((x + px, y + py), fill=(0, 0, 0))

        # Draw airplane on top
        for px, py in airplane_pixels:
            draw.point((x + px, y + py), fill=color)
    
    def _get_font_height(self, font) -> int:
        """Get the height of a font for proper spacing calculations."""
        try:
            if hasattr(font, 'size'):
                # For PIL ImageFont
                return font.size
            else:
                # For BDF fonts or other types, estimate based on common sizes
                return 8  # Default fallback
        except Exception:
            return 8  # Safe fallback
    
    # flightaware.<nested key> -> the deprecated flat key it replaced.
    _FA_FLAT_KEYS = {
        'api_key': 'flightaware_api_key',
        'enabled': 'flight_plan_enabled',
        'max_api_calls_per_hour': 'max_api_calls_per_hour',
        'daily_api_budget': 'daily_api_budget',
        'cache_ttl_hours': 'flight_plan_cache_ttl_hours',
        'min_callsign_length': 'min_callsign_length',
        'airline_callsign_prefixes': 'airline_callsign_prefixes',
        'background_service': 'background_service',
    }

    # The deprecated flat keys' schema defaults. The core merges these into
    # every config, so a flat value only means "the user set this" when it
    # differs from them.
    _FA_FLAT_DEFAULTS = {
        'flight_plan_enabled': False,
        'max_api_calls_per_hour': 25,
        'daily_api_budget': 60,
        'flight_plan_cache_ttl_hours': 12,
        'min_callsign_length': 4,
        'airline_callsign_prefixes': [],
        'background_service': {'enabled': True, 'fetch_interval_hours': 4, 'max_calls_per_run': 10},
    }

    @staticmethod
    def _resolve_fa_value(config: Dict, key: str, default=None):
        """One FlightAware setting, resolved between the nested and flat forms.

        The nested ``flightaware`` section is what the web UI shows, so it
        decides. The core merges its schema defaults into every config, so the
        nested keys are always present and the old rule -- nested wins whenever
        present -- silently replaced every legacy flat value with a default.

        - ``api_key``: the nested key when it is set, else the legacy flat
          ``flightaware_api_key`` (the README told people to put it in
          config_secrets.json under that name). A key alone never makes a
          paid call; ``flightaware.enabled`` has to be on as well.
        - ``enabled``: only ``flightaware.enabled``. The legacy
          ``flight_plan_enabled`` is not read: it has been overwritten with the
          default since the nested section arrived, so honouring it now would
          restart paid calls on boards whose owners see the toggle off.
        - everything else: nested, falling back to the flat key only when the
          nested key is absent altogether (a config the core did not merge).
        """
        fa = config.get('flightaware')
        if not isinstance(fa, dict):
            fa = {}
        flat_key = FlightTrackerPlugin._FA_FLAT_KEYS.get(key, key)
        if key == 'api_key':
            return fa.get('api_key') or config.get(flat_key) or (default if default is not None else '')
        if key == 'enabled':
            return bool(fa.get('enabled', False))
        if key in fa:
            return fa[key]
        return config.get(flat_key, default)

    @staticmethod
    def _normalize_flightaware_config(config: Dict, log=None) -> None:
        """Write the resolved FlightAware settings onto the flat keys.

        enrichment/flightaware.py and the enrichment factory read the flat
        names, so they must carry the same values _fa_config() returns. See
        _resolve_fa_value() for which form wins. Legacy flat values that are
        set but not used are logged, so a user who followed old instructions
        learns where the setting went.
        """
        fa = config.get('flightaware')
        if not isinstance(fa, dict):
            fa = {}
        ignored = []
        for nested_key, flat_key in FlightTrackerPlugin._FA_FLAT_KEYS.items():
            if nested_key == 'api_key':
                continue
            if nested_key in fa or nested_key == 'enabled':
                raw = config.get(flat_key)
                flat_default = FlightTrackerPlugin._FA_FLAT_DEFAULTS.get(flat_key)
                resolved = FlightTrackerPlugin._resolve_fa_value(config, nested_key)
                if raw is not None and raw != flat_default and raw != resolved:
                    ignored.append(flat_key)
        for nested_key, flat_key in FlightTrackerPlugin._FA_FLAT_KEYS.items():
            if nested_key in fa or nested_key in ('api_key', 'enabled'):
                config[flat_key] = FlightTrackerPlugin._resolve_fa_value(config, nested_key)
        if ignored and log is not None:
            log.warning(
                "[Flight Tracker] Legacy FlightAware setting(s) %s are not used: set them in "
                "the FlightAware section (flightaware.*) instead. Paid calls need "
                "flightaware.enabled on.", ", ".join(ignored))

    def _fa_config(self, key, default=None):
        """Read one FlightAware setting (see _resolve_fa_value)."""
        return self._resolve_fa_value(self.config, key, default)

    def _is_callsign_worth_fetching(self, callsign: str) -> bool:
        """Determine if a callsign is worth fetching flight plan data for."""
        return is_callsign_worth_fetching(callsign, self.min_callsign_length, self.airline_callsign_prefixes)
    
    def _categorize_aircraft(self, callsign: str) -> str:
        """Categorize aircraft based on callsign patterns."""
        return categorize_aircraft(callsign, self.airline_callsign_prefixes)
    
    def _check_rate_limit(self) -> bool:
        """Check if we're within API rate limits and daily budget."""
        current_time = time.time()
        current_date = datetime.now().date()
        
        # A new month starts the spend count again.
        month = (current_date.year, current_date.month)
        if getattr(self, '_usage_month', None) != month:
            self.monthly_api_calls = 0
            self._usage_month = month

        # Reset daily counter if new day
        if self.last_reset_date != current_date:
            self.api_calls_today = 0
            self.last_reset_date = current_date
            self.logger.info(f"[Flight Tracker] Daily API budget reset: {self._effective_daily_budget()} calls available")

        # Check daily budget first (more restrictive)
        budget = self._effective_daily_budget()
        if self.api_calls_today >= budget:
            self.logger.warning(f"[Flight Tracker] Daily API budget reached: {self.api_calls_today}/{budget} calls today")
            return False
        
        # Check hourly rate limit
        hour_ago = current_time - 3600  # 1 hour ago
        self.api_call_timestamps = [ts for ts in self.api_call_timestamps if ts > hour_ago]
        
        if len(self.api_call_timestamps) >= self.max_api_calls_per_hour:
            self.logger.warning(f"[Flight Tracker] Hourly rate limit reached: {len(self.api_call_timestamps)}/{self.max_api_calls_per_hour} calls in the last hour")
            return False
        
        return True
    
    def _record_api_call(self):
        """Record an API call for rate limiting and cost monitoring."""
        current_time = time.time()
        self.api_call_timestamps.append(current_time)
        self.api_calls_today += 1
        self.monthly_api_calls += 1
        
        # Calculate current costs
        current_cost = self.monthly_api_calls * self.cost_per_call
        budget_usage = current_cost / self.monthly_budget
        
        # Log cost information
        self.logger.info(f"[Flight Tracker] API call recorded. Today: {self.api_calls_today}/{self._effective_daily_budget()}, "
                   f"Monthly: {self.monthly_api_calls} calls (${current_cost:.2f}), "
                   f"Budget usage: {budget_usage:.1%}")
        
        # Budget warning
        if budget_usage >= self.budget_warning_threshold:
            self.logger.warning(f"[Flight Tracker] BUDGET WARNING: {budget_usage:.1%} of monthly budget used "
                          f"(${current_cost:.2f}/${self.monthly_budget:.2f})")
        
        if budget_usage >= 0.95:
            self.logger.error("[Flight Tracker] EMERGENCY STOP: 95% of the monthly budget reached. "
                              "No more FlightAware calls until next month.")

    def _effective_daily_budget(self) -> int:
        """Today's call allowance: the configured daily_api_budget, capped at 40
        after the 15th, and 0 once 95% of the month's spend is used.

        Worked out on each check. It used to be written back into
        daily_api_budget, so the mid-month cap carried into the next month
        and the emergency stop never lifted until a restart -- and the month's
        call count never reset either.
        """
        if self.monthly_api_calls * self.cost_per_call >= 0.95 * self.monthly_budget:
            return 0
        if datetime.now().day > 15:  # After mid-month, be more conservative
            return min(self.daily_api_budget, 40)
        return self.daily_api_budget
    
    
    def _fetch_aircraft_data(self) -> Optional[Dict]:
        """Fetch aircraft data from SkyAware API.

        The last good payload is kept in memory, not on disk. It is only ever
        read to cover a failed poll, by this same process seconds after it was
        written, so the round-trip through the cache was pure SD-card wear --
        and it is the plugin's largest single write by a wide margin.

        It also expires quickly. The old on-disk read took cache_manager.get's
        default max_age of 300s, so a receiver outage could hand back a
        five-minute-old sky and the map would draw aircraft where they
        demonstrably were not; a jet covers some 40 miles in that time.
        """
        if time.time() < self._fetch_retry_after:
            # The receiver is unreachable and the backoff has not elapsed.
            # Skipping the call is the point: it is what keeps a dead host from
            # costing a connect timeout on the shared update worker every poll.
            return self._recent_raw_payload()

        try:
            response = requests.get(self.skyaware_url, timeout=5)
            response.raise_for_status()
            data = response.json()

            if self._fetch_failures:
                self.logger.info(
                    "[Flight Tracker] SkyAware reachable again after %d failed "
                    "attempt(s)", self._fetch_failures)
                self._fetch_failures = 0
                self._fetch_retry_after = 0.0

            self._last_raw_payload = data
            self._last_raw_payload_at = time.time()
            self._last_raw_payload_mono = time.monotonic()
            self._last_raw_payload_lag = payload_lag(
                data.get('now'), source_send_time(response, self._last_raw_payload_at))

            self.logger.debug(f"[Flight Tracker] Fetched data: {len(data.get('aircraft', []))} aircraft")
            return data
        except requests.exceptions.RequestException as e:
            self._fetch_failures += 1
            backoff = min(
                _FETCH_BACKOFF_BASE_SECONDS * 2 ** (self._fetch_failures - 1),
                _FETCH_BACKOFF_MAX_SECONDS)
            self._fetch_retry_after = time.time() + backoff
            # Report while the wait is still growing, then go quiet: a receiver
            # that stays down is not news once per poll.
            log = (self.logger.error if backoff < _FETCH_BACKOFF_MAX_SECONDS
                   else self.logger.debug)
            log("[Flight Tracker] Failed to fetch aircraft data: %s "
                "(attempt %d, retrying in %ds)", e, self._fetch_failures, backoff)
            return self._recent_raw_payload()

    def _recent_raw_payload(self) -> Optional[Dict]:
        """The last payload, if it is still recent enough to stand in for now."""
        if self._last_raw_payload is None:
            return None

        age = time.time() - self._last_raw_payload_at
        if age > FALLBACK_MAX_AGE_SECONDS:
            self.logger.info(
                "[Flight Tracker] Last known aircraft data is %.0fs old; showing "
                "nothing rather than a stale sky", age)
            self._last_raw_payload = None
            return None

        self.logger.info(
            "[Flight Tracker] Using last known aircraft data (%.0fs old)", age)
        return self._last_raw_payload
    
    # -------------------------------------------------------------------------
    # FlightRadar24 data source methods
    # -------------------------------------------------------------------------

    # Compact lookup table: airline ICAO (3-char) -> short display name.
    # Used as a zero-cost fallback when FR24 detail has not been fetched yet.
    _AIRLINE_ICAO_NAMES: Dict[str, str] = {
        'AAL': 'American', 'UAL': 'United', 'DAL': 'Delta', 'SWA': 'Southwest',
        'JBU': 'JetBlue', 'ASQ': 'SkyWest', 'ENY': 'Envoy', 'FFT': 'Frontier',
        'NKS': 'Spirit', 'BAW': 'British', 'AFR': 'Air France', 'DLH': 'Lufthansa',
        'KLM': 'KLM', 'SAS': 'SAS', 'IBE': 'Iberia', 'EZY': 'easyJet',
        'RYR': 'Ryanair', 'AUA': 'Austrian', 'SWR': 'Swiss', 'AZA': 'Alitalia',
        'TAP': 'TAP Air', 'QFA': 'Qantas', 'SIA': 'Singapore', 'CCA': 'Air China',
        'CSN': 'China Southern', 'CES': 'China Eastern', 'KAL': 'Korean Air',
        'ANA': 'ANA', 'JAL': 'Japan Air', 'EAL': 'Emirates', 'UAE': 'Emirates',
        'QTR': 'Qatar', 'ETH': 'Ethiopian', 'THY': 'Turkish', 'SVA': 'Saudia',
        'UPS': 'UPS', 'FDX': 'FedEx', 'GTI': 'Atlas Air', 'DHL': 'DHL',
        'ABX': 'ABX Air', 'CPZ': 'CommuteAir', 'WN': 'Southwest', 'AA': 'American',
        'UA': 'United', 'DL': 'Delta', 'B6': 'JetBlue', 'NK': 'Spirit',
        'F9': 'Frontier', 'G4': 'Allegiant',
    }

    def _get_fr24_bounds(self) -> str:
        """Compute FR24 bounds string (laMax,laMin,loMin,loMax) from center + radius."""
        # Approximate degree offset for the configured radius
        lat_deg = self.map_radius_miles / 69.0
        lon_deg = self.map_radius_miles / (69.0 * math.cos(math.radians(self.center_lat)))
        la_max = round(self.center_lat + lat_deg, 6)
        la_min = round(self.center_lat - lat_deg, 6)
        lo_min = round(self.center_lon - lon_deg, 6)
        lo_max = round(self.center_lon + lon_deg, 6)
        return f"{la_max},{la_min},{lo_min},{lo_max}"

    def _fetch_fr24_feed(self) -> Optional[Dict[str, Dict]]:
        """Fetch real-time flight data from FlightRadar24 feed.js.

        Returns a dict keyed by ICAO hex with normalized aircraft dicts that
        match the format used by _process_aircraft_data output.  Also stores
        the raw FR24 flight ID inside each dict as 'fr24_id' so we can later
        call the detail endpoint if needed.
        """
        bounds = self._get_fr24_bounds()
        url = "https://data-cloud.flightradar24.com/zones/fcgi/feed.js"
        params = {
            "bounds": bounds,
            "faa": 1, "satellite": 1, "mlat": 1, "flarm": 1,
            "adsb": 1, "gnd": 0, "air": 1, "vehicles": 0,
            "estimated": 1, "maxage": FR24_MAX_AGE_SECONDS, "gliders": 0, "stats": 1,
        }
        try:
            response = requests.get(url, params=params, headers=self._fr24_headers, timeout=10)
            response.raise_for_status()
            raw = response.json()
        except Exception:
            self.logger.exception("[Flight Tracker] FR24 feed fetch failed")
            return None

        received_mono = time.monotonic()
        current_time = time.time()
        result: Dict[str, Dict] = {}

        for fr24_id, entry in raw.items():
            # The response contains metadata keys that are not flight arrays
            if not isinstance(entry, list) or len(entry) < 13:
                continue

            icao = str(entry[0]).upper() if entry[0] else ''
            if not icao:
                continue

            lat = entry[1] if isinstance(entry[1], (int, float)) else None
            lon = entry[2] if isinstance(entry[2], (int, float)) else None
            if lat is None or lon is None:
                continue

            distance_miles = self._calculate_distance(lat, lon, self.center_lat, self.center_lon)
            if distance_miles > self.map_radius_miles:
                continue

            heading = entry[3] if len(entry) > 3 else 0
            altitude = entry[4] if len(entry) > 4 else 0
            speed = entry[5] if len(entry) > 5 else 0
            aircraft_type_code = entry[8] if len(entry) > 8 else ''
            registration = entry[9] if len(entry) > 9 else ''
            origin_iata = entry[11] if len(entry) > 11 else ''
            destination_iata = entry[12] if len(entry) > 12 else ''
            flight_number = entry[13] if len(entry) > 13 else ''
            on_ground = bool(entry[14]) if len(entry) > 14 else False
            callsign = str(entry[16]).strip() if len(entry) > 16 and entry[16] else flight_number
            airline_icao = str(entry[18]).strip() if len(entry) > 18 and entry[18] else ''

            if not callsign:
                callsign = icao

            if on_ground:
                altitude = 0

            color = self._altitude_to_color(altitude)

            # Resolve a human-readable airline name from the lookup table
            airline_name = self._AIRLINE_ICAO_NAMES.get(airline_icao, '')
            # entry[10] is the position's epoch time; see fr24_pos_age.
            pos_age, pos_stale = position_age(fr24_pos_age(entry, current_time))

            result[icao] = {
                'icao': icao,
                'fr24_id': fr24_id,
                'callsign': callsign,
                'registration': registration,
                'lat': lat,
                'lon': lon,
                'altitude': altitude,
                'speed': speed,
                'heading': heading,
                'aircraft_type': aircraft_type_code,
                'origin': origin_iata,
                'destination': destination_iata,
                'airline_icao': airline_icao,
                'airline_name': airline_name,
                'distance_miles': distance_miles,
                'color': color,
                'last_seen': current_time,
                'on_ground': on_ground,
                'pos_age': pos_age,
                'pos_stale': pos_stale,
                'track_valid': is_real_track(heading),
                'received_mono': received_mono,
            }

        self.logger.info(f"[Flight Tracker] FR24 feed returned {len(result)} aircraft in range ({self.map_radius_miles}mi)")
        return result

    def _fetch_fr24_detail(self, fr24_id: str) -> Optional[Dict]:
        """Fetch flight detail from FR24 clickhandler endpoint.

        Returns parsed JSON or None on failure.  Results are cached internally
        for fr24_detail_cache_ttl seconds.
        """
        # Check internal cache first
        cached = self.fr24_detail_cache.get(fr24_id)
        if cached and time.time() - cached.get('_fetched_at', 0) < self.fr24_detail_cache_ttl:
            return cached

        url = "https://data-live.flightradar24.com/clickhandler/"
        throttle = self._fr24_detail_throttle
        try:
            response = requests.get(url, params={"flight": fr24_id}, headers=self._fr24_headers, timeout=8)
            if response.status_code == 429:
                wait = throttle.note_rate_limited(_retry_after_seconds(response))
                self.logger.warning(
                    "[Flight Tracker] FR24 detail lookups rate limited, pausing them for %.0fs", wait)
                return None
            response.raise_for_status()
            data = response.json()
            data['_fetched_at'] = time.time()
            self.fr24_detail_cache[fr24_id] = data
            self._evict_fr24_detail_cache()
            throttle.note_success()
            return data
        except Exception as e:
            throttle.note_error()
            self.logger.warning(f"[Flight Tracker] FR24 detail fetch failed for {fr24_id}: {e}")
            return None

    # Enough for every aircraft a busy area shows within the TTL; the cap only
    # bites when the TTL alone would let the cache grow without bound.
    FR24_DETAIL_CACHE_MAX = 500

    def _evict_fr24_detail_cache(self) -> None:
        """Drop expired FR24 details, then the oldest past the size cap.

        Entries were only ever TTL-checked on read, so every flight seen stayed
        in memory for the life of the process.
        """
        now = time.time()
        cache = self.fr24_detail_cache
        for key in [k for k, v in cache.items()
                    if now - v.get('_fetched_at', 0) >= self.fr24_detail_cache_ttl]:
            del cache[key]
        overflow = len(cache) - self.FR24_DETAIL_CACHE_MAX
        if overflow > 0:
            for key in sorted(cache, key=lambda k: cache[k].get('_fetched_at', 0))[:overflow]:
                del cache[key]

    def _enrich_aircraft_from_fr24_detail(self, aircraft: Dict) -> None:
        """Fetch FR24 detail for an aircraft and apply airline name + timing fields in-place."""
        fr24_id = aircraft.get('fr24_id')
        if not fr24_id:
            return

        detail = self._fetch_fr24_detail(fr24_id)
        if not detail:
            return

        # Full airline name
        airline = detail.get('airline') or {}
        if airline.get('name') and not aircraft.get('airline_name'):
            aircraft['airline_name'] = airline['name']

        # Full airport names for progress calculation
        airport = detail.get('airport') or {}
        origin_info = airport.get('origin') or {}
        dest_info = airport.get('destination') or {}
        origin_pos = origin_info.get('position') or {}
        dest_pos = dest_info.get('position') or {}
        if origin_pos.get('latitude') and origin_pos.get('longitude') and not aircraft.get('origin_lat'):
            aircraft['origin_lat'] = origin_pos['latitude']
            aircraft['origin_lon'] = origin_pos['longitude']
        if dest_pos.get('latitude') and dest_pos.get('longitude') and not aircraft.get('dest_lat'):
            aircraft['dest_lat'] = dest_pos['latitude']
            aircraft['dest_lon'] = dest_pos['longitude']

        # Timing / delay data
        time_data = detail.get('time') or {}
        aircraft['fr24_time'] = time_data

    def _update_from_fr24(self) -> None:
        """Fetch primary aircraft data from FR24 and update self.aircraft_data."""
        feed = self._fetch_fr24_feed()
        if feed is None:
            return

        current_time = time.time()
        for icao, new_info in feed.items():
            existing = self.aircraft_data.get(icao, {})
            # Preserve previously fetched detail fields
            for field in ('airline_name', 'origin_lat', 'origin_lon', 'dest_lat', 'dest_lon', 'fr24_time'):
                if field in existing and field not in new_info:
                    new_info[field] = existing[field]
            self.aircraft_data[icao] = new_info

            # Update trail
            if self.show_trails:
                if icao not in self.aircraft_trails:
                    self.aircraft_trails[icao] = []
                self.aircraft_trails[icao].append((new_info['lat'], new_info['lon'], current_time))
                self._trim_trail(icao)

        # Remove stale aircraft
        stale = [icao for icao, info in self.aircraft_data.items()
                 if current_time - info['last_seen'] > 60]
        for icao in stale:
            del self.aircraft_data[icao]
            self.aircraft_trails.pop(icao, None)

        # Queue FR24 detail fetches for close/interesting aircraft
        for icao, info in sorted(self.aircraft_data.items(), key=lambda x: x[1]['distance_miles']):
            fr24_id = info.get('fr24_id')
            if fr24_id and fr24_id not in self.fr24_detail_cache:
                if self._is_callsign_worth_fetching(info.get('callsign', '')):
                    self.pending_fr24_details[fr24_id] = icao

        self._update_flight_records()

    #: A run of failed fetches is warned about once, then at most this often.
    NO_DATA_WARN_EVERY_S = 300.0

    def _note_no_data(self) -> None:
        """Log a fetch that returned nothing, without a warning per tick.

        The fetcher's throttle holds requests back on purpose (pacing to the
        provider's limit, or a rate-limit pause it already announced), and
        with update_interval near that pace about every other tick is such a
        skip. Those are expected and go to debug. A real failure warns once,
        then every NO_DATA_WARN_EVERY_S while it lasts.
        """
        if getattr(self._fetcher, "last_skipped", False):
            self.logger.debug("[Flight Tracker] %s: request held back by the throttle", self.data_source)
            return
        now = time.time()
        if getattr(self, "_no_data_since", None) is None:
            self._no_data_since = now
            self._no_data_warned_at = 0.0
        if now - getattr(self, "_no_data_warned_at", 0.0) >= self.NO_DATA_WARN_EVERY_S:
            self._no_data_warned_at = now
            self.logger.warning("[Flight Tracker] %s: no data received%s", self.data_source,
                                "" if now - self._no_data_since < 1 else
                                f" (for {now - self._no_data_since:.0f}s)")
        else:
            self.logger.debug("[Flight Tracker] %s: no data received", self.data_source)

    def _update_from_fetcher(self) -> None:
        """Fetch aircraft data via self._fetcher (adsbfi, adsblol, opensky) and integrate results.

        The fetcher returns pre-normalized dicts (icao, callsign, aircraft_type, …)
        rather than raw SkyAware JSON, so this bypasses _process_aircraft_data.

        Fetches with a wider stats radius so all_aircraft_data covers more than the
        map display area, matching the SkyAware behaviour where stats are computed
        from the full receiver range rather than just the map radius subset.
        """
        # Fetch a wider area for stats (3× map radius, capped at 100 miles so we
        # don't hammer the public API with enormous bounding boxes). Never fetch
        # less than the proximity/overhead radius, otherwise a proximity_distance_miles
        # larger than 3× the map radius would silently never see its aircraft.
        stats_radius = min(max(self.map_radius_miles * 3, self.proximity_distance_miles), 100)
        result = self._fetcher.fetch(
            self.center_lat,
            self.center_lon,
            stats_radius,
            self.altitude_colors,
        )
        if result is None:
            self._note_no_data()
            return
        if getattr(self, "_no_data_since", None) is not None:
            self.logger.info("[Flight Tracker] %s: receiving data again after %.0fs",
                             self.data_source, time.time() - self._no_data_since)
            self._no_data_since = None

        current_time = time.time()
        _ENRICH_PRESERVE = (
            'origin', 'destination', 'airline_name', 'airline_icao',
            'fr24_id', 'origin_lat', 'origin_lon', 'dest_lat', 'dest_lon', 'fr24_time',
        )

        for icao, new_info in result.items():
            # Derive airline_icao from callsign prefix when not already set (e.g. UAL410 → UAL)
            if not new_info.get('airline_icao'):
                cs = new_info.get('callsign', '')
                if cs and len(cs) >= 4 and cs[:3].isalpha() and cs[:3].upper() != cs.upper():
                    new_info['airline_icao'] = cs[:3].upper()

            # Preserve previously enriched fields (FR24 enrichment, adsbnet, etc.)
            for store in (self.all_aircraft_data, self.aircraft_data):
                existing = store.get(icao)
                if existing:
                    for field in _ENRICH_PRESERVE:
                        if field in existing and field not in new_info:
                            new_info[field] = existing[field]

            # all_aircraft_data = full stats pool (everything in stats_radius)
            # aircraft_data = map/area display (only within map_radius_miles)
            self.all_aircraft_data[icao] = new_info
            if new_info['distance_miles'] <= self.map_radius_miles:
                self.aircraft_data[icao] = new_info
            elif icao in self.aircraft_data:
                del self.aircraft_data[icao]
                self.aircraft_trails.pop(icao, None)

            if self.show_trails and new_info['distance_miles'] <= self.map_radius_miles:
                if icao not in self.aircraft_trails:
                    self.aircraft_trails[icao] = []
                self.aircraft_trails[icao].append((new_info['lat'], new_info['lon'], current_time))
                self._trim_trail(icao)

        # Remove stale aircraft
        stale = [icao for icao, info in self.aircraft_data.items()
                 if current_time - info['last_seen'] > 60]
        for icao in stale:
            del self.aircraft_data[icao]
            self.aircraft_trails.pop(icao, None)
        stale_all = [icao for icao, info in self.all_aircraft_data.items()
                     if current_time - info['last_seen'] > 60]
        for icao in stale_all:
            del self.all_aircraft_data[icao]

        self._update_flight_records()

    def _maybe_refresh_fr24_enrichment(self) -> None:
        """Enrichment mode: call FR24 feed on a slower cadence to fill in
        origin/destination/aircraft type for aircraft already tracked via SkyAware."""
        current_time = time.time()
        if current_time - self.last_fr24_enrichment < self.fr24_enrichment_interval:
            return
        self.last_fr24_enrichment = current_time

        self.logger.info("[Flight Tracker] Refreshing FR24 enrichment data")
        feed = self._fetch_fr24_feed()
        if not feed:
            return

        # Index FR24 data by ICAO hex and update aircraft_data fields
        matched = 0
        for icao, fr24_info in feed.items():
            if icao in self.aircraft_data:
                ac = self.aircraft_data[icao]
                # Only fill in fields that are missing or unknown
                if not ac.get('origin') and fr24_info.get('origin'):
                    ac['origin'] = fr24_info['origin']
                if not ac.get('destination') and fr24_info.get('destination'):
                    ac['destination'] = fr24_info['destination']
                if (not ac.get('aircraft_type') or ac['aircraft_type'] == 'Unknown') and fr24_info.get('aircraft_type'):
                    ac['aircraft_type'] = fr24_info['aircraft_type']
                if not ac.get('airline_icao') and fr24_info.get('airline_icao'):
                    ac['airline_icao'] = fr24_info['airline_icao']
                if not ac.get('airline_name') and fr24_info.get('airline_name'):
                    ac['airline_name'] = fr24_info['airline_name']
                if not ac.get('fr24_id') and fr24_info.get('fr24_id'):
                    ac['fr24_id'] = fr24_info['fr24_id']

                # Queue for FR24 detail fetch (airline full name, airport coords, timing)
                fr24_id = ac.get('fr24_id')
                if fr24_id and fr24_id not in self.pending_fr24_details:
                    if self._is_callsign_worth_fetching(ac.get('callsign', '')):
                        self.pending_fr24_details[fr24_id] = icao

                matched += 1

        self.logger.info(f"[Flight Tracker] FR24 enrichment matched {matched}/{len(self.aircraft_data)} tracked aircraft")
        self._update_flight_records()

    def _background_fetch_fr24_details(self) -> None:
        """Fetch FR24 detail for queued flights (airline name, airport positions, timing)."""
        if not self.pending_fr24_details:
            return

        # Up to 3 per update cycle, at the throttle's pace. While it holds
        # lookups back (pacing, or a pause after a 429) the rest stay queued
        # for a later cycle instead of being dropped and re-queued at once.
        to_process = list(self.pending_fr24_details.items())[:3]
        for fr24_id, icao in to_process:
            if self._fr24_detail_throttle.should_skip():
                return
            if icao in self.aircraft_data:
                self._enrich_aircraft_from_fr24_detail(self.aircraft_data[icao])
            del self.pending_fr24_details[fr24_id]

    # -------------------------------------------------------------------------
    # Flight record tracking (all-time closest / farthest)
    # -------------------------------------------------------------------------

    def _load_flight_records(self) -> None:
        """Load persisted closest/farthest records from disk."""
        try:
            if self._flight_records_path.exists():
                with open(self._flight_records_path) as f:
                    data = json.load(f)
                self._closest_record = data.get('closest')
                self._farthest_record = data.get('farthest')
                self.logger.info(f"[Flight Tracker] Loaded flight records: closest={self._closest_record and self._closest_record.get('callsign')}, farthest={self._farthest_record and self._farthest_record.get('callsign')}")
        except Exception as e:
            self.logger.warning(f"[Flight Tracker] Could not load flight records: {e}")

    def _save_flight_records(self) -> None:
        """Persist closest/farthest records to disk."""
        try:
            self._flight_records_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._flight_records_path, 'w') as f:
                json.dump({'closest': self._closest_record, 'farthest': self._farthest_record}, f, indent=2)
        except Exception as e:
            self.logger.warning(f"[Flight Tracker] Could not save flight records: {e}")

    def _make_record_snapshot(self, aircraft: Dict) -> Dict:
        """Create a storable snapshot of a flight for record keeping."""
        return {
            'callsign': aircraft.get('callsign', ''),
            'distance_miles': aircraft.get('distance_miles', 0),
            'altitude': aircraft.get('altitude', 0),
            'speed': aircraft.get('speed', 0),
            'aircraft_type': aircraft.get('aircraft_type', ''),
            'origin': aircraft.get('origin', ''),
            'destination': aircraft.get('destination', ''),
            'airline_name': aircraft.get('airline_name', ''),
            'timestamp': datetime.now().isoformat(),
        }

    def _update_flight_records(self) -> None:
        """Check current aircraft against all-time closest/farthest records."""
        if not self.flight_records_enabled or not self.aircraft_data:
            return

        updated = False
        for ac in self.aircraft_data.values():
            dist = ac.get('distance_miles', 0)
            if self._closest_record is None or dist < self._closest_record['distance_miles']:
                self._closest_record = self._make_record_snapshot(ac)
                self.logger.info(f"[Flight Tracker] New closest record: {ac['callsign']} at {dist:.3f} miles")
                updated = True
            if self._farthest_record is None or dist > self._farthest_record['distance_miles']:
                self._farthest_record = self._make_record_snapshot(ac)
                self.logger.info(f"[Flight Tracker] New farthest record: {ac['callsign']} at {dist:.1f} miles")
                updated = True

        if updated:
            self._save_flight_records()

    # -------------------------------------------------------------------------
    # Flight progress / delay helpers
    # -------------------------------------------------------------------------

    def _compute_flight_progress(self, aircraft: Dict) -> Optional[float]:
        """Return flight progress as a 0.0-1.0 fraction if lat/lon for origin
        and destination are available, otherwise None."""
        origin_lat = aircraft.get('origin_lat')
        origin_lon = aircraft.get('origin_lon')
        dest_lat = aircraft.get('dest_lat')
        dest_lon = aircraft.get('dest_lon')
        if None in (origin_lat, origin_lon, dest_lat, dest_lon):
            return None

        total = self._calculate_distance(origin_lat, origin_lon, dest_lat, dest_lon)
        if total < 1:
            return None

        flown = self._calculate_distance(origin_lat, origin_lon, aircraft['lat'], aircraft['lon'])
        return max(0.0, min(1.0, flown / total))

    def _format_delay(self, aircraft: Dict) -> Optional[str]:
        """Return a short delay string like 'ON TIME', '+15m', or None."""
        time_data = aircraft.get('fr24_time') or {}
        # FR24 time structure varies; try scheduled vs actual arrival
        scheduled = time_data.get('scheduled') or {}
        real = time_data.get('real') or {}
        estimated = time_data.get('estimated') or {}

        scheduled_arrival = scheduled.get('arrival') or scheduled.get('arr')
        actual_arrival = real.get('arrival') or real.get('arr') or estimated.get('arrival') or estimated.get('arr')

        if not scheduled_arrival or not actual_arrival:
            return None

        try:
            delay_minutes = round((actual_arrival - scheduled_arrival) / 60)
        except (TypeError, ValueError):
            return None

        if delay_minutes <= 0:
            return 'ON TIME'
        return f'+{delay_minutes}m'

    def _delay_color(self, delay_str: Optional[str]) -> Tuple[int, int, int]:
        """Return a color for a delay string."""
        if not delay_str or delay_str == 'ON TIME':
            return (0, 200, 0)
        try:
            mins = int(delay_str.replace('+', '').replace('m', ''))
        except ValueError:
            return (200, 200, 200)
        if mins < 30:
            return (255, 255, 0)   # Yellow
        if mins < 60:
            return (255, 150, 0)   # Orange
        return (255, 50, 50)       # Red

    def _enrich_from_offline_db(self) -> None:
        """Fill in aircraft_type from SkyAware's db endpoint or offline FAA DB."""
        needs_enrichment = [
            (icao, ac) for icao, ac in self.aircraft_data.items()
            if not ac.get('aircraft_type') or ac['aircraft_type'] == 'Unknown'
        ]
        if not needs_enrichment:
            return

        # Try SkyAware db endpoint first (lightweight HTTP lookups grouped by prefix)
        if self.data_source == 'skyaware' and self.skyaware_url:
            self._enrich_from_skyaware_db(needs_enrichment)
            # Re-check what still needs enrichment after SkyAware DB
            needs_enrichment = [
                (icao, ac) for icao, ac in needs_enrichment
                if not ac.get('aircraft_type') or ac['aircraft_type'] == 'Unknown'
            ]
            if not needs_enrichment:
                return

        # Fallback to offline FAA database for remaining aircraft
        if not self.use_offline_db:
            return
        for icao, ac in needs_enrichment:
            info = self._get_aircraft_info_from_database(icao)
            if info:
                if info.get('type_aircraft'):
                    ac['aircraft_type'] = info['type_aircraft']
                elif info.get('manufacturer') and info.get('model'):
                    ac['aircraft_type'] = f"{info['manufacturer']} {info['model']}"
                if info.get('registration') and not ac.get('registration'):
                    ac['registration'] = info['registration']

    #: How long a /db/<PREFIX>.json the feeder does not serve is remembered as
    #: absent. Which prefix files exist is a property of the SkyAware install,
    #: not a transient condition, so a 404 is worth remembering -- but not
    #: forever, in case the feeder is upgraded underneath us.
    #:
    #: Without this the misses were re-requested every enrichment pass: measured
    #: on 2026-09-19, 10,503 404s in a day against one feeder, the same handful
    #: of prefixes roughly 1,700 times each, and 24% of every HTTP request the
    #: rig made. Same shape as the negative-miss cache in the core's logo helper.
    _SKYAWARE_DB_MISS_TTL = 600.0
    #: A network error says nothing about whether the file exists, so it is held
    #: for much less -- just long enough not to retry every pass while the
    #: feeder is down.
    _SKYAWARE_DB_ERROR_TTL = 60.0

    def _enrich_from_skyaware_db(self, aircraft_list) -> None:
        """Enrich aircraft type from the SkyAware db JSON files served alongside aircraft.json.

        The SkyAware web server exposes /db/<PREFIX>.json files containing
        aircraft type/registration keyed by hex suffix.  For ICAO A0E000,
        fetch /db/A0.json and look up key E000.

        Prefixes the feeder does not serve are remembered as absent for
        _SKYAWARE_DB_MISS_TTL rather than re-requested every pass.
        """
        # Derive base URL: strip /data/aircraft.json to get SkyAware root
        base = self.skyaware_url
        for suffix in ('/data/aircraft.json', '/aircraft.json'):
            if base.endswith(suffix):
                base = base[:-len(suffix)]
                break

        # Group by 2-char hex prefix to batch requests
        by_prefix: Dict[str, list] = {}
        for icao, ac in aircraft_list:
            prefix = icao[:2].upper()
            by_prefix.setdefault(prefix, []).append((icao, ac))

        if not hasattr(self, '_skyaware_db_cache'):
            self._skyaware_db_cache: Dict[str, Dict] = {}
        if not hasattr(self, '_skyaware_db_absent'):
            # prefix -> monotonic deadline before which we do not ask again
            self._skyaware_db_absent: Dict[str, float] = {}

        now = time.monotonic()
        enriched = 0
        for prefix, items in by_prefix.items():
            db_data = self._skyaware_db_cache.get(prefix)
            if db_data is None and now < self._skyaware_db_absent.get(prefix, 0.0):
                # Known-absent and still inside its hold-off window.
                db_data = {}
            elif db_data is None:
                try:
                    url = f"{base}/db/{prefix}.json"
                    resp = requests.get(url, timeout=3)
                    if resp.status_code == 200:
                        db_data = resp.json()
                        self._skyaware_db_cache[prefix] = db_data
                    else:
                        db_data = {}
                        # Only a definitive "not here" earns the long hold. A
                        # 5xx says the feeder is unwell, not that the file is
                        # missing -- same class as a connection error -- and
                        # holding those for ten minutes would keep a recovered
                        # feeder suppressed long after it came back.
                        ttl = (self._SKYAWARE_DB_MISS_TTL
                               if resp.status_code == 404
                               else self._SKYAWARE_DB_ERROR_TTL)
                        self._skyaware_db_absent[prefix] = now + ttl
                except (requests.RequestException, IOError, json.JSONDecodeError) as e:
                    self.logger.debug(f"[Flight Tracker] SkyAware DB fetch failed for prefix {prefix}: {e}")
                    db_data = {}
                    self._skyaware_db_absent[prefix] = now + self._SKYAWARE_DB_ERROR_TTL

            for icao, ac in items:
                suffix = icao[2:].upper()
                entry = db_data.get(suffix, {})
                if entry.get('t'):
                    ac['aircraft_type'] = entry['t']
                    enriched += 1
                if entry.get('r') and not ac.get('registration'):
                    ac['registration'] = entry['r']

        if enriched:
            self.logger.info(f"[Flight Tracker] SkyAware DB enriched {enriched}/{len(aircraft_list)} aircraft with type data")

    def _ensure_database_loaded(self) -> None:
        """Lazy-load the aircraft database on first use.
        
        This defers loading the 70MB database until it's actually needed,
        significantly speeding up plugin initialization.
        """
        if self.aircraft_db_loaded:
            return  # Already attempted to load (successful or not)
        
        self.aircraft_db_loaded = True
        
        if not self.use_offline_db:
            self.logger.debug("[Flight Tracker] Offline database disabled in config")
            return
        
        try:
            load_start = time.time()
            self.aircraft_db = AircraftDatabase(
                self.aircraft_db_cache_dir,
                refresh_interval_days=self.offline_db_update_interval_days,
                auto_update=self.offline_db_auto_update,
            )
            load_time = time.time() - load_start
            stats = self.aircraft_db.get_stats()
            self.logger.info(f"[Flight Tracker] Offline aircraft database loaded: {stats['total_aircraft']} aircraft, {stats['database_size_mb']:.1f}MB in {load_time:.2f}s")
            if stats['last_update']:
                self.logger.info(f"[Flight Tracker] Database last updated: {stats['last_update']}")
        except Exception as e:
            self.logger.warning(f"[Flight Tracker] Failed to load offline aircraft database: {e}")
            self.aircraft_db = None
    
    def _get_aircraft_info_from_database(self, icao24: str, registration: str = None) -> Optional[Dict]:
        """Get aircraft information from offline database.
        
        Args:
            icao24: ICAO24 hex code
            registration: Optional registration number
            
        Returns:
            Dictionary with aircraft info or None
        """
        # Lazy-load database on first use
        self._ensure_database_loaded()
        
        if not self.aircraft_db:
            return None
        
        # Try ICAO24 first
        info = self.aircraft_db.lookup_by_icao24(icao24)
        
        # Try registration as fallback
        if not info and registration:
            info = self.aircraft_db.lookup_by_registration(registration)
        
        return info
    
    def _get_flight_plan_data(self, callsign: str, icao24: str = None) -> Dict[str, str]:
        """Get flight plan data for a callsign (origin/destination) and aircraft info.

        Priority order:
          1. FR24 enrichment cache (already in aircraft_data — free, no API)
          2. Offline FAA database (aircraft type only, no API)
          3. FlightAware AeroAPI (if enabled and key configured)

        Args:
            callsign: Flight callsign
            icao24: ICAO24 hex code for cache/database lookup

        Returns:
            Dictionary with origin, destination, and aircraft_type
        """
        # Always provide aircraft type categorization as fallback
        aircraft_category = self._categorize_aircraft(callsign)

        # Priority 0: Check aircraft_data for already-enriched FR24 data
        if icao24:
            icao_upper = icao24.upper()
            ac = self.aircraft_data.get(icao_upper)
            if ac:
                origin = ac.get('origin') or ''
                destination = ac.get('destination') or ''
                aircraft_type = ac.get('aircraft_type') or ''
                airline_name = ac.get('airline_name') or ''
                if origin or destination or aircraft_type:
                    self.logger.debug(f"[Flight Tracker] FR24 enrichment hit for {callsign}: {origin}->{destination} ({aircraft_type})")
                    return {
                        'origin': origin or 'Unknown',
                        'destination': destination or 'Unknown',
                        'aircraft_type': aircraft_type or aircraft_category,
                        'airline_name': airline_name,
                        'source': 'fr24',
                    }
        
        # Try offline database first for aircraft type info
        aircraft_type = 'Unknown'
        if self.aircraft_db and icao24:
            db_info = self._get_aircraft_info_from_database(icao24, callsign)
            if db_info:
                # Build aircraft type string from database info
                if db_info.get('manufacturer') and db_info.get('model'):
                    aircraft_type = f"{db_info['manufacturer']} {db_info['model']}"
                elif db_info.get('type_aircraft'):
                    aircraft_type = db_info['type_aircraft']
                elif db_info.get('model'):
                    aircraft_type = db_info['model']
                
                self.logger.debug(f"[Flight Tracker] Found {callsign} in offline DB: {aircraft_type}")
                
                # If we got aircraft type from database, return early without API call
                # We still don't have origin/destination, but that's okay for most use cases
                return {
                    'origin': 'Unknown',
                    'destination': 'Unknown', 
                    'aircraft_type': aircraft_type,
                    'registration': db_info.get('registration', 'Unknown'),
                    'operator': db_info.get('operator', 'Unknown'),
                    'source': 'offline_db'
                }
        
        if not self.flight_plan_enabled:
            self.logger.debug(f"[Flight Tracker] Flight plan disabled for {callsign} (flight_plan_enabled=False)")
            return {'origin': 'Unknown', 'destination': 'Unknown', 'aircraft_type': aircraft_type or aircraft_category}
        
        if not self.flightaware_api_key:
            self.logger.info(f"[Flight Tracker] No API key configured for {callsign}")
            return {'origin': 'Unknown', 'destination': 'Unknown', 'aircraft_type': aircraft_category}
        
        # Check if callsign is worth fetching (cost control)
        if not self._is_callsign_worth_fetching(callsign):
            self.logger.info(f"[Flight Tracker] Skipping flight plan fetch for {callsign} (not worth fetching - category: {aircraft_category})")
            return {'origin': 'Unknown', 'destination': 'Unknown', 'aircraft_type': aircraft_category}
        
        # Cache first: a cached plan costs no call, so it is served even when
        # the budget is spent (the limit used to be checked first).
        cache_key = f"flight_plan_{callsign}"
        cached_data = self.cache_manager.get(cache_key, max_age=self.cache_ttl_seconds)
        
        if cached_data:
            self.logger.debug(f"[Flight Tracker] Using cached flight plan for {callsign}")
            return cached_data

        # Check rate limiting
        if not self._check_rate_limit():
            self.logger.warning(f"[Flight Tracker] Rate limit reached, skipping API call for {callsign}")
            return {'origin': 'Unknown', 'destination': 'Unknown', 'aircraft_type': aircraft_category}
        
        self.logger.info(f"[Flight Tracker] Fetching flight plan data for {callsign}")
        
        try:
            # FlightAware AeroAPI integration
            url = f"https://aeroapi.flightaware.com/aeroapi/flights/{callsign}"
            headers = {"x-apikey": self.flightaware_api_key}
            
            response = requests.get(url, headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json()
                
                # Handle the API response format - it returns an array of flights
                if 'flights' in data and data['flights']:
                    # Get the first (most recent) flight
                    flight = data['flights'][0]
                    
                    # Try multiple field names for aircraft type
                    aircraft_type = (
                        flight.get('aircraft_type') or 
                        flight.get('aircraft', {}).get('type') or
                        flight.get('type') or
                        'Unknown'
                    )
                    
                    flight_plan = {
                        'origin': flight.get('origin', {}).get('code', 'Unknown'),
                        'destination': flight.get('destination', {}).get('code', 'Unknown'),
                        'aircraft_type': aircraft_type
                    }
                    
                    # Log the full flight data for debugging (first time only)
                    self.logger.debug(f"[Flight Tracker] API response keys for {callsign}: {list(flight.keys())}")
                else:
                    # Fallback for single flight response format
                    aircraft_type = (
                        data.get('aircraft_type') or 
                        data.get('aircraft', {}).get('type') or
                        data.get('type') or
                        'Unknown'
                    )
                    
                    flight_plan = {
                        'origin': data.get('origin', {}).get('code', 'Unknown'),
                        'destination': data.get('destination', {}).get('code', 'Unknown'),
                        'aircraft_type': aircraft_type
                    }
                
                # Cache using the cache manager
                self.cache_manager.set(cache_key, flight_plan)
                self._record_api_call()
                self.logger.info(f"[Flight Tracker] Successfully fetched and cached flight plan for {callsign}: {flight_plan['origin']} -> {flight_plan['destination']} ({flight_plan['aircraft_type']})")
                return flight_plan
            else:
                self.logger.warning(f"[Flight Tracker] API returned status {response.status_code} for {callsign}: {response.text[:100]}")
                return {'origin': 'Unknown', 'destination': 'Unknown', 'aircraft_type': 'Unknown'}
                
        except Exception as e:
            self.logger.warning(f"[Flight Tracker] Failed to fetch flight plan for {callsign}: {e}")
            return {'origin': 'Unknown', 'destination': 'Unknown', 'aircraft_type': 'Unknown'}
    
    def _process_aircraft_data(self, data: Dict, received_mono: Optional[float] = None,
                               lag: float = 0.0) -> None:
        """Process and update aircraft data.

        ``received_mono`` is the time.monotonic() the payload arrived; each
        aircraft's position was ``seen_pos`` seconds old at the payload's
        ``now``, and ``lag`` seconds older by the time it was sent (payload_lag).
        Omitted, the payload is taken to have arrived now, as it was made.
        """
        if not data or 'aircraft' not in data:
            self.logger.warning("[Flight Tracker] No aircraft data in response")
            return
        if received_mono is None:
            received_mono = time.monotonic()
        
        total_aircraft = len(data['aircraft'])
        # Trace, not news: the Summary line below reports the same total, and
        # this pair ran every few seconds. Lazy %-args so a disabled level
        # costs nothing.
        self.logger.debug("[Flight Tracker] Processing %d aircraft from SkyAware",
                          total_aircraft)
        
        current_time = time.time()
        active_icao = set()
        aircraft_with_position = 0
        aircraft_in_range = 0
        
        for aircraft in data['aircraft']:
            # Extract required fields
            icao = aircraft.get('hex', '').upper()
            if not icao:
                continue
            
            # Check if aircraft has valid position
            lat = aircraft.get('lat')
            lon = aircraft.get('lon')
            if lat is None or lon is None:
                continue
            
            aircraft_with_position += 1
            
            # Calculate distance from center
            distance_miles = self._calculate_distance(lat, lon, self.center_lat, self.center_lon)
            
            # Track whether in radius for map/area modes
            in_range = distance_miles <= self.map_radius_miles
            if in_range:
                aircraft_in_range += 1

            active_icao.add(icao)
            
            # Extract other fields
            altitude = aircraft.get('alt_baro', aircraft.get('alt_geom', 0))
            if altitude == 'ground':
                altitude = 0

            callsign = aircraft.get('flight', '').strip() or icao
            speed = aircraft.get('gs', 0)  # Ground speed in knots
            heading = aircraft.get('track', aircraft.get('heading', 0))
            track_valid = is_real_track(aircraft.get('track', aircraft.get('heading')))
            registration = aircraft.get('r', '')  # Registration/tail number
            aircraft_type = aircraft.get('t', 'Unknown')
            on_ground = aircraft.get('alt_baro') == 'ground'
            category = aircraft.get('category', '')  # ICAO wake turbulence category
            # SkyAware baro_rate is ft/min, geom_rate is also ft/min
            vertical_rate = aircraft.get('baro_rate', aircraft.get('geom_rate'))

            # Calculate color based on altitude
            color = self._altitude_to_color(altitude)
            pos_age, pos_stale = position_age(seen_pos_age(aircraft, lag))

            # Derive airline ICAO from callsign (e.g. UAL410 -> UAL, SWA2447 -> SWA)
            airline_icao = ''
            if callsign and len(callsign) >= 4 and callsign[:3].isalpha() and not callsign[:3] == callsign:
                airline_icao = callsign[:3].upper()

            # Build aircraft dict
            aircraft_info = {
                'icao': icao,
                'callsign': callsign,
                'registration': registration,
                'airline_icao': airline_icao,
                'lat': lat,
                'lon': lon,
                'altitude': altitude,
                'speed': speed,
                'heading': heading,
                'vertical_rate': vertical_rate,
                'aircraft_type': aircraft_type,
                'distance_miles': distance_miles,
                'on_ground': on_ground,
                'category': category,
                'color': color,
                'last_seen': current_time,
                'pos_age': pos_age,
                'pos_stale': pos_stale,
                'track_valid': track_valid,
                'received_mono': received_mono,
            }
            
            # Update aircraft data — all_aircraft_data for stats, aircraft_data for map/area
            # Preserve FR24-enriched fields that SkyAware doesn't provide
            for store in (self.all_aircraft_data, self.aircraft_data):
                existing = store.get(icao)
                if existing:
                    for field in ('origin', 'destination', 'airline_name', 'airline_icao', 'fr24_id',
                                  'origin_lat', 'origin_lon', 'dest_lat', 'dest_lon', 'fr24_time'):
                        if field in existing and field not in aircraft_info:
                            aircraft_info[field] = existing[field]

            self.all_aircraft_data[icao] = aircraft_info
            if in_range:
                self.aircraft_data[icao] = aircraft_info
            elif icao in self.aircraft_data:
                # Aircraft moved out of range — remove from map/area data
                del self.aircraft_data[icao]
                self.aircraft_trails.pop(icao, None)
            if not in_range:
                continue
            
            # Update trail if enabled
            if self.show_trails:
                if icao not in self.aircraft_trails:
                    self.aircraft_trails[icao] = []
                
                self.aircraft_trails[icao].append((lat, lon, current_time))
                
                # Limit trail length
                self._trim_trail(icao)
        
        # Clean up old aircraft (not seen in last 60 seconds)
        stale_icao = [icao for icao, info in self.aircraft_data.items()
                      if current_time - info['last_seen'] > 60]
        for icao in stale_icao:
            del self.aircraft_data[icao]
            if icao in self.aircraft_trails:
                del self.aircraft_trails[icao]
        stale_all = [icao for icao, info in self.all_aircraft_data.items()
                     if current_time - info['last_seen'] > 60]
        for icao in stale_all:
            del self.all_aircraft_data[icao]
        
        # This ran on every poll -- roughly every five seconds, so ~690 lines
        # per half hour, most of the device's log volume and a steady trickle
        # of SD writes for a line that usually repeats itself.
        #
        # Keyed on what the plugin actually shows: aircraft in range and
        # tracked. Total and With-position jitter every poll as distant
        # traffic drifts in and out of the receiver, so keying on them
        # collapsed almost nothing (343 lines -> 210 on measured data);
        # keying on these two gives 343 -> 67. The jittery counts still ride
        # along in the message, where they cost nothing.
        summary = (aircraft_in_range, len(self.aircraft_data))
        last_logged = getattr(self, '_last_summary_log', 0.0)
        message = ("[Flight Tracker] Summary - Total: %d, With position: %d, "
                   "In range (%smi): %d, Tracking: %d, Removed stale: %d")
        args = (total_aircraft, aircraft_with_position, self.map_radius_miles,
                aircraft_in_range, len(self.aircraft_data), len(stale_icao))
        # The heartbeat keeps a quiet sky from looking like a stalled tracker.
        if summary != getattr(self, '_last_summary', None) or \
                current_time - last_logged >= 300:
            self.logger.info(message, *args)
            self._last_summary_log = current_time
        else:
            self.logger.debug(message, *args)
        self._last_summary = summary
        self._update_flight_records()
    
    def _altitude_to_color(self, altitude: float) -> Tuple[int, int, int]:
        """Convert altitude to color using smooth gradient interpolation matching the altitude scale."""
        return altitude_to_color(altitude, self.altitude_colors)
    
    def _calculate_zoom_level(self) -> int:
        """Calculate the appropriate zoom level for tile detail.
        
        This determines tile detail level, NOT the geographic area shown.
        The area is controlled by map_radius_miles independently.
        """
        effective_radius = self.map_radius_miles / self.zoom_factor
        
        # Choose zoom level based on desired detail, not scale
        # We'll scale the tiles to fit the desired radius afterward
        if effective_radius <= 5:
            return 12  # High detail for very local areas
        elif effective_radius <= 25:
            return 11  # Good detail for city/regional areas
        elif effective_radius <= 100:
            return 10  # Regional detail
        elif effective_radius <= 300:
            return 9   # State-level detail
        elif effective_radius <= 600:
            return 8   # Multi-state detail
        elif effective_radius <= 1200:
            return 7   # Country-level detail
        else:
            return 6   # Continental detail
    
    def _calculate_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calculate distance between two lat/lon points in miles using Haversine formula."""
        return haversine_miles(lat1, lon1, lat2, lon2)
    
    def _latlon_to_pixel(self, lat: float, lon: float) -> Optional[Tuple[int, int]]:
        """Convert lat/lon to pixel coordinates on the display."""
        return self._project_to_pixel(
            lat, lon, self.center_lat, self.center_lon,
            self.map_radius_miles / self.zoom_factor,
            self.display_width, self.display_height)

    def _project_to_pixel(self, lat: float, lon: float, center_lat: float,
                          center_lon: float, effective_radius: float,
                          display_width: int, display_height: int) -> Optional[Tuple[int, int]]:
        """Project lat/lon onto a display_width x display_height map.

        Takes the view explicitly so a snapshot can be projected with the
        centre and radius it was published with, at the size being drawn.
        """
        x, y, distance_miles, bearing_rad, pixels_per_mile = self._project_exact(
            lat, lon, center_lat, center_lon, effective_radius, display_width, display_height)

        # Map to display coordinates (center is at display_width/2, display_height/2)
        x_pixel = int(x)
        y_pixel = int(y)

        # Debug logging. Guarded: an f-string is formatted even with DEBUG off,
        # and this runs for every point the map projects.
        if self.logger.isEnabledFor(logging.DEBUG):
            self.logger.debug(f"[Flight Tracker] Converting ({lat:.6f}, {lon:.6f}) to pixel ({x_pixel}, {y_pixel})")
            self.logger.debug(f"[Flight Tracker] Distance: {distance_miles:.2f}mi, Bearing: {math.degrees(bearing_rad):.1f}°, Pixels/mile: {pixels_per_mile:.2f}, Radius: {effective_radius:.1f}mi")
        
        # Check if within display bounds
        if 0 <= x_pixel < display_width and 0 <= y_pixel < display_height:
            return (x_pixel, y_pixel)
        
        # Rate limit bounds warnings to prevent spam
        coord_key = f"{lat:.6f},{lon:.6f}"
        current_time = time.time()
        
        last_warned = self.bounds_warning_cache.get(coord_key)
        if last_warned is None or current_time - last_warned > self.bounds_warning_interval:
            self.logger.debug(f"[Flight Tracker] Coordinate ({lat}, {lon}) -> pixel ({x_pixel}, {y_pixel}) is outside display bounds {display_width}x{display_height}")
            self.bounds_warning_cache[coord_key] = current_time

        # Every new off-screen position adds a key, so drop the expired ones
        # (they would log again anyway). At most once per interval: this runs
        # on the render path for every trail point. It iterates a copy -- the
        # Vegas redraw projects without the plugin lock, and another thread
        # adding a key mid-iteration would raise.
        if current_time - getattr(self, '_bounds_warning_pruned_at', 0.0) > self.bounds_warning_interval:
            self.bounds_warning_cache = {
                k: t for k, t in dict(self.bounds_warning_cache).items()
                if current_time - t <= self.bounds_warning_interval
            }
            self._bounds_warning_pruned_at = current_time

        return None

    def _project_exact(self, lat: float, lon: float, center_lat: float,
                       center_lon: float, effective_radius: float,
                       display_width: int, display_height: int) -> Tuple[float, float, float, float, float]:
        """Where lat/lon falls on the map, unrounded and on screen or not.

        Returns ``(x, y, distance_miles, bearing_rad, pixels_per_mile)``.
        _project_to_pixel truncates x and y; the gliding map adds a
        displacement first. One computation for both, so an aircraft carried
        on by nothing lands on exactly the pixel it always did.
        """
        # Calculate pixels per mile based on the DESIRED display radius
        # This ensures we show exactly map_radius_miles * 2 across the display

        # The display shows (effective_radius * 2) miles across
        # Calculate pixels per mile to fit this area
        pixels_per_mile = display_width / (effective_radius * 2)

        # Calculate distance in miles from center to aircraft
        distance_miles = self._calculate_distance(center_lat, center_lon, lat, lon)

        # Calculate bearing from center to aircraft (in radians)
        lat1_rad = math.radians(center_lat)
        lat2_rad = math.radians(lat)
        delta_lon_rad = math.radians(lon - center_lon)

        x = math.sin(delta_lon_rad) * math.cos(lat2_rad)
        y = math.cos(lat1_rad) * math.sin(lat2_rad) - math.sin(lat1_rad) * math.cos(lat2_rad) * math.cos(delta_lon_rad)
        bearing_rad = math.atan2(x, y)

        # Convert distance and bearing to pixel offset from center
        pixel_distance = distance_miles * pixels_per_mile
        offset_x = pixel_distance * math.sin(bearing_rad)
        offset_y = -pixel_distance * math.cos(bearing_rad)  # Negative because screen Y increases downward

        # Center is at display_width/2, display_height/2
        return (display_width / 2 + offset_x, display_height / 2 + offset_y,
                distance_miles, bearing_rad, pixels_per_mile)
    
    def _latlon_to_tile_coords(self, lat: float, lon: float, zoom: int) -> Tuple[int, int]:
        """Convert lat/lon to tile coordinates for a given zoom level."""
        n = 2.0 ** zoom
        x = int((lon + 180.0) / 360.0 * n)
        y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
        return (x, y)
    
    def _get_tile_urls(self, x: int, y: int, zoom: int) -> List[str]:
        """Get multiple tile URLs to try in order of preference."""
        # If custom tile server is configured, use it for all requests
        if self.custom_tile_server:
            # Remove trailing slash if present
            base_url = self.custom_tile_server.rstrip('/')
            return [f"{base_url}/tile/{zoom}/{x}/{y}.png"]
        
        if self.tile_provider == 'osm':
            # Use multiple OSM mirrors to avoid blocking
            return [
                f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png",
                f"https://a.tile.openstreetmap.org/{zoom}/{x}/{y}.png",
                f"https://b.tile.openstreetmap.org/{zoom}/{x}/{y}.png",
                f"https://c.tile.openstreetmap.org/{zoom}/{x}/{y}.png"
            ]
        elif self.tile_provider == 'carto':
            return [
                f"https://cartodb-basemaps-a.global.ssl.fastly.net/light_all/{zoom}/{x}/{y}.png",
                f"https://cartodb-basemaps-b.global.ssl.fastly.net/light_all/{zoom}/{x}/{y}.png",
                f"https://cartodb-basemaps-c.global.ssl.fastly.net/light_all/{zoom}/{x}/{y}.png",
                f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png"  # Fallback to OSM
            ]
        elif self.tile_provider == 'carto_dark':
            return [
                f"https://cartodb-basemaps-a.global.ssl.fastly.net/dark_all/{zoom}/{x}/{y}.png",
                f"https://cartodb-basemaps-b.global.ssl.fastly.net/dark_all/{zoom}/{x}/{y}.png",
                f"https://cartodb-basemaps-c.global.ssl.fastly.net/dark_all/{zoom}/{x}/{y}.png",
                f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png"  # Fallback to OSM
            ]
        elif self.tile_provider == 'stamen':
            return [
                f"https://stamen-tiles.a.ssl.fastly.net/terrain/{zoom}/{x}/{y}.png",
                f"https://stamen-tiles.b.ssl.fastly.net/terrain/{zoom}/{x}/{y}.png",
                f"https://stamen-tiles-c.a.ssl.fastly.net/terrain/{zoom}/{x}/{y}.png",
                f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png"  # Fallback to OSM
            ]
        elif self.tile_provider == 'esri':
            return [
                f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{zoom}/{y}/{x}",
                f"https://services.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{zoom}/{y}/{x}",
                f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png"  # Fallback to OSM
            ]
        else:
            # Default to OSM with multiple mirrors
            return [
                f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png",
                f"https://a.tile.openstreetmap.org/{zoom}/{x}/{y}.png",
                f"https://b.tile.openstreetmap.org/{zoom}/{x}/{y}.png",
                f"https://c.tile.openstreetmap.org/{zoom}/{x}/{y}.png"
            ]
    
    def _get_tile_cache_path(self, x: int, y: int, zoom: int) -> Path:
        """Get the cache file path for a tile."""
        return self.tile_cache_dir / f"{self._tile_source_tag()}_{zoom}_{x}_{y}.png"

    def _tile_source_tag(self) -> str:
        """The name tiles are cached under: one per source actually fetched.

        Tiles were cached under the provider name even when a custom tile
        server (on by default) supplied them, so changing or clearing the
        server kept serving the old server's tiles for up to cache_ttl_hours
        (a year by default). The default server keeps the provider name the
        existing caches were written under; another server gets a short hash
        of its URL, and no server at all gets its own tag.
        """
        server = (self.custom_tile_server or '').strip().rstrip('/')
        if server == DEFAULT_TILE_SERVER:
            return self.tile_provider
        if server:
            return "custom-" + hashlib.sha1(server.encode("utf-8")).hexdigest()[:8]
        return f"{self.tile_provider}-direct"
    
    def _is_tile_cached(self, x: int, y: int, zoom: int) -> bool:
        """Check if a tile is cached and not expired."""
        cache_path = self._get_tile_cache_path(x, y, zoom)
        if not cache_path.exists():
            return False
        
        # Check if tile is not expired
        tile_age = time.time() - cache_path.stat().st_mtime
        return tile_age < (self.cache_ttl_hours * 3600)
    
    # The grid can reach max_tiles(16) per axis, i.e. 16x16, and a default
    # config already needs 110 tiles. A cap below that means the render path
    # can never queue a full map in one pass, so the map stays partial across
    # several update cycles -- which is what made the partial-composite and
    # failure-rate bugs above reachable in the first place.
    _MAX_TILES_WANTED = 256

    def _note_tile_wanted(self, x: int, y: int, zoom: int) -> None:
        """Record a cache miss the render thread refused to wait for."""
        with self._tiles_wanted_lock:
            if len(self._tiles_wanted) < self._MAX_TILES_WANTED:
                self._tiles_wanted.add((x, y, zoom))

    def _prefetch_map_tiles(self) -> None:
        """Fetch the tiles the render path went without, off the render thread.

        Called from update(), which the plugin manager runs on its update
        worker. A tile that times out here costs nothing visible; the same
        fetch on the render thread froze the marquee for three seconds.

        The existing failure cooldown still applies, so an unreachable server
        is not hammered -- it just stops being the display's problem.
        """
        with self._tiles_wanted_lock:
            wanted = sorted(self._tiles_wanted)
            self._tiles_wanted.clear()
        if not wanted:
            return
        if time.time() < self._tile_network_blocked_until:
            return

        # Bounded per cycle. Each fetch waits up to _TILE_TIMEOUT_SECONDS, and
        # PluginExecutor gives update() 30s in total, so draining a full queue
        # of slow-but-succeeding fetches would overrun the budget and be logged
        # as a failed update. The cooldown below only rescues us from a server
        # that *fails*, not one that is merely slow. Whatever is left over goes
        # back on the queue for the next cycle.
        deadline = time.time() + _PREFETCH_BUDGET_SECONDS
        fetched = 0
        remaining = []
        for i, (x, y, zoom) in enumerate(wanted):
            if time.time() < self._tile_network_blocked_until:
                # The cooldown tripped mid-run; stop rather than queue behind
                # a server that has already said no.
                remaining = wanted[i:]
                break
            if time.time() >= deadline:
                remaining = wanted[i:]
                break
            if self._fetch_tile(x, y, zoom, allow_network=True) is not None:
                fetched += 1
        if remaining:
            with self._tiles_wanted_lock:
                for item in remaining:
                    if len(self._tiles_wanted) < self._MAX_TILES_WANTED:
                        self._tiles_wanted.add(item)
        if fetched:
            self.logger.info(
                "[Flight Tracker] Prefetched %d/%d map tile(s) off the render "
                "thread%s", fetched, len(wanted),
                f" ({len(remaining)} left for the next cycle)" if remaining else "")

    def _fetch_tile(self, x: int, y: int, zoom: int,
                    allow_network: bool = True) -> Optional[Image.Image]:
        """Fetch a map tile, using cache if available.

        allow_network=False serves the cache only and never opens a socket.
        The render thread passes False: a tile normally arrives in tens of
        milliseconds, but an unreachable one costs the full timeout, and on
        the render thread that is a frozen marquee. Measured on a live rig at
        3458ms, 3377ms and 3479ms in one session -- the cooldown below bounded
        it to one such freeze per five minutes rather than removing it.

        Prefetching from update() (see _prefetch_map_tiles) fills the cache on
        the worker thread instead, so the render path finds what it needs.
        """
        from PIL import Image as PILImage
        
        cache_path = self._get_tile_cache_path(x, y, zoom)
        
        # Try to load from cache first
        if self._is_tile_cached(x, y, zoom):
            try:
                return PILImage.open(cache_path)
            except Exception as e:
                self.logger.warning(f"[Flight Tracker] Failed to load cached tile {x},{y},{zoom}: {e}")
        
        # Uncached. Callers on the render thread never wait for the network;
        # the map renders with the tiles it does have and the prefetch fills
        # the gap for next time.
        if not allow_network:
            self._note_tile_wanted(x, y, zoom)
            return None

        # Give up immediately while the server is known bad.
        if time.time() < self._tile_network_blocked_until:
            return None

        # Fetch from server - try multiple URLs
        urls = self._get_tile_urls(x, y, zoom)
        
        for i, url in enumerate(urls):
            try:
                self.logger.debug(f"[Flight Tracker] Fetching tile {x},{y} at zoom {zoom} from: {url}")
                
                response = requests.get(url, timeout=_TILE_TIMEOUT_SECONDS)
                response.raise_for_status()
                
                # Check if we got an error page instead of a tile
                content_type = response.headers.get('content-type', '').lower()
                if 'text/html' in content_type or 'text/plain' in content_type:
                    self.logger.debug(f"[Flight Tracker] Got HTML/text response from {url}")
                    continue  # Try next URL
                
                # Validate by decoding the body, not by measuring it. A tile
                # that is entirely one colour -- open water, desert, any square
                # with no features in it -- is a valid tile that compresses to
                # around 100 bytes. Rejecting bodies under 2KB, and rejecting
                # images that were more than 80% a single colour, discarded
                # exactly those tiles: a coastal or rural view could never
                # fetch the empty half of its grid.
                #
                # That mattered more than a missing tile, because with a custom
                # tile server _get_tile_urls() returns a single URL. One
                # rejected ocean tile exhausted the list, tripped
                # _block_tile_network(), and every remaining tile in the grid
                # then returned None for the whole cooldown -- so the map
                # rendered with no background at all rather than with one gap.
                try:
                    import io
                    tile_img = PILImage.open(io.BytesIO(response.content))
                    tile_img.load()  # force decode now: truncated bodies raise here
                except Exception as e:
                    self.logger.debug(f"[Flight Tracker] Not a decodable image from {url}: {e}")
                    continue  # Try next URL

                # An error page rendered as an image would not be tile-shaped.
                if tile_img.size[0] < 100 or tile_img.size[1] < 100:
                    self.logger.debug(f"[Flight Tracker] Tile image too small: {tile_img.size}")
                    continue  # Try next URL
                
                # If we get here, we have a valid tile
                self.logger.debug(f"[Flight Tracker] ✓ Successfully fetched tile from URL {i+1}: {url}")
                self.logger.debug(f"[Flight Tracker]   Tile size: {len(response.content)} bytes, Content-Type: {response.headers.get('content-type', 'unknown')}")
                
                # Save to cache
                try:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(cache_path, 'wb') as f:
                        f.write(response.content)
                    self.logger.debug(f"[Flight Tracker] Cached tile {x},{y},{zoom}")
                    # Reset cache error count on successful cache
                    if self.cache_error_count > 0:
                        self.cache_error_count = 0
                    return PILImage.open(cache_path)
                except (PermissionError, OSError) as e:
                    self.logger.warning(f"[Flight Tracker] Could not save tile to cache {cache_path}: {e}")
                    # Track cache error
                    self.cache_error_count += 1
                    # Continue without caching - create a temporary file
                    import tempfile
                    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.png')
                    temp_file.write(response.content)
                    temp_file.close()
                    return PILImage.open(temp_file.name)
                
            except Exception as e:
                self.logger.warning(f"[Flight Tracker] Failed to fetch tile from {url}: {e}")
                if i == len(urls) - 1:  # Last URL failed
                    self._block_tile_network()
                    return None
                continue  # Try next URL

        # If we get here, all URLs failed
        self._block_tile_network()
        return None

    def _block_tile_network(self) -> None:
        """Serve tiles from cache alone for a while after a failure.

        One tile failing means the server or the network is unavailable, and
        every other tile in the grid is about to discover the same thing at
        the same price. Since this runs on the render thread, paying it once
        is a frozen scroll and paying it per tile is a stopped one.
        """
        self._tile_network_blocked_until = time.time() + _TILE_FAILURE_COOLDOWN
        self.logger.warning(
            "[Flight Tracker] Tile fetch failed; using cached tiles only for "
            "%.0fs so the scroll does not stall on every remaining tile",
            _TILE_FAILURE_COOLDOWN)
    
    def _get_map_background(self, center_lat: float, center_lon: float,
                            allow_network: bool = True) -> Optional[Image.Image]:
        """Get the map background for the current view."""
        if not self.map_bg_enabled:
            return None
        
        # Check if we should disable due to too many cache errors
        if self.disable_on_cache_error and self.cache_error_count >= self.max_cache_errors:
            self.logger.warning(f"[Flight Tracker] Disabling map background due to {self.cache_error_count} cache errors")
            return None
        
        # Calculate appropriate zoom level based on map radius and zoom factor
        zoom = self._calculate_zoom_level()
        effective_radius = self.map_radius_miles / self.zoom_factor
        
        self.logger.debug(f"[Flight Tracker] Map zoom calculation: radius={self.map_radius_miles}mi, zoom_factor={self.zoom_factor}, effective_radius={effective_radius:.2f}mi, zoom={zoom}")
        
        # Check if we can reuse a cached composite map. The cached image has
        # already been cropped to the display aspect ratio and resized to the
        # display, so the size is part of the identity — not just center and
        # zoom. Rotation and Vegas render the same map at different widths.
        current_center = (round(center_lat, 4), round(center_lon, 4))
        current_size = (self.display_width, self.display_height)
        if self.last_map_center != current_center or self.last_map_zoom != zoom:
            # Moved or re-zoomed: every size we hold is stale.
            self.cached_map_bgs.clear()
        else:
            cached = self.cached_map_bgs.get(current_size)
            if cached is not None:
                # Same view at a size we've already composed, reuse it
                return cached

        # A partial composite from moments ago, while none of the tiles it
        # went without has arrived since: composing again would decode and
        # resize every tile it does have into the same picture.
        if not allow_network:
            partial = self._reusable_partial_bg((current_center, zoom, current_size))
            if partial is not None:
                return partial

        # Calculate tile coordinates for center
        center_x, center_y = self._latlon_to_tile_coords(center_lat, center_lon, zoom)
        
        # Calculate how many tiles we need to cover the display
        # Each tile covers a certain lat/lon area, adjusted by zoom_factor
        lat_degrees = (effective_radius * 2) / 69.0
        lon_degrees = lat_degrees / math.cos(math.radians(center_lat))
        
        # Calculate tile coverage - optimize for reasonable number of tiles
        tiles_per_degree = 2 ** zoom
        
        # Calculate base tile coverage
        base_tiles_x = max(1, int(lon_degrees * tiles_per_degree / 360.0 * 2))
        base_tiles_y = max(1, int(lat_degrees * tiles_per_degree / 360.0 * 2))
        
        # Limit maximum tiles to prevent excessive fetching
        max_tiles = 16  # 4x4 maximum
        tiles_x = min(max_tiles, max(2, base_tiles_x + 2))  # Add 2 for buffer
        tiles_y = min(max_tiles, max(2, base_tiles_y + 2))  # Add 2 for buffer
        
        self.logger.debug(f"[Flight Tracker] Tile calculation: base=({base_tiles_x}x{base_tiles_y}), final=({tiles_x}x{tiles_y}), total={tiles_x * tiles_y}")
        
        # Log tile server being used
        if self.custom_tile_server:
            self.logger.debug(f"[Flight Tracker] Using custom tile server: {self.custom_tile_server}")
        else:
            self.logger.debug(f"[Flight Tracker] Using tile provider: {self.tile_provider}")
        
        # Calculate tile bounds
        start_x = center_x - tiles_x // 2
        start_y = center_y - tiles_y // 2
        
        # Create composite image
        composite_width = tiles_x * self.tile_size
        composite_height = tiles_y * self.tile_size
        composite = Image.new('RGB', (composite_width, composite_height), (0, 0, 0))
        
        # Fetch and composite tiles.
        #
        # A tile the render thread declined to wait for is *deferred*, not
        # failed: the prefetch in update() will fetch it a moment later. The
        # two have to be counted separately, because the failure branch below
        # disables the map background for the rest of the session above 50%
        # -- and on a cold cache every tile is a deferral, so counting them as
        # failures switched the map off permanently on the second frame after
        # startup.
        tiles_fetched = 0
        failed_tiles = []
        deferred_tiles = []
        
        for ty in range(tiles_y):
            for tx in range(tiles_x):
                tile_x = start_x + tx
                tile_y = start_y + ty
                
                # Fetch tile (reduced logging for performance)
                tile_img = self._fetch_tile(tile_x, tile_y, zoom,
                                            allow_network=allow_network)
                if tile_img:
                    # Ensure tile is in RGB mode for proper compositing
                    if tile_img.mode != 'RGB':
                        tile_img = tile_img.convert('RGB')
                    
                    # Paste tile into composite
                    paste_x = tx * self.tile_size
                    paste_y = ty * self.tile_size
                    composite.paste(tile_img, (paste_x, paste_y))
                    tiles_fetched += 1
                    self.logger.debug(f"[Flight Tracker] ✓ Placed tile {tile_x},{tile_y} at ({paste_x},{paste_y})")
                elif allow_network:
                    failed_tiles.append((tile_x, tile_y))
                    self.logger.warning(f"[Flight Tracker] ✗ Failed to fetch tile {tile_x},{tile_y}")
                else:
                    # Cache miss on the render path: _fetch_tile has queued it
                    # for the prefetch rather than blocking the marquee.
                    deferred_tiles.append((tile_x, tile_y))
        
        if tiles_fetched == 0:
            self.logger.debug(
                "[Flight Tracker] No map tiles available yet (%d deferred to the "
                "prefetch)", len(deferred_tiles))
            return None
        
        # Log summary of failed tiles
        if failed_tiles:
            self.logger.warning(f"[Flight Tracker] Failed to fetch {len(failed_tiles)} tiles: {failed_tiles}")
            # If more than 50% of tiles failed, disable map background
            failure_rate = len(failed_tiles) / (tiles_x * tiles_y)
            if failure_rate > 0.5:
                self.logger.warning(f"[Flight Tracker] High tile failure rate ({failure_rate:.1%}), disabling map background")
                self.map_bg_enabled = False
                return None
        else:
            self.logger.debug("[Flight Tracker] All tiles fetched successfully")
        
        # Calculate what geographic area the tiles natively show at this zoom level
        world_pixels_at_zoom = self.tile_size * (2 ** zoom)
        pixels_per_degree_lon_native = world_pixels_at_zoom / 360.0
        # Adjust for latitude (longitude degrees get smaller as you move away from equator)
        meters_per_degree_lat = 111000  # approximately 111km or 69 miles per degree
        miles_per_degree_lat = 69.0
        miles_per_degree_lon = miles_per_degree_lat * math.cos(math.radians(center_lat))
        
        pixels_per_mile_at_zoom = pixels_per_degree_lon_native / miles_per_degree_lon
        
        # Calculate what we WANT to show (effective_radius * 2 miles wide)
        desired_miles_wide = effective_radius * 2

        # Calculate how many pixels we need to crop from the composite to get the desired geographic area
        # maintaining the display aspect ratio to avoid stretching
        crop_width_needed = int(desired_miles_wide * pixels_per_mile_at_zoom)
        # Calculate height based on display aspect ratio to avoid stretching when we resize
        crop_height_needed = int(crop_width_needed * (self.display_height / self.display_width))
        
        # Find the center tile and position within it
        center_tile_x = center_x - start_x
        center_tile_y = center_y - start_y
        
        # Calculate position within the center tile
        center_lon_in_tile = (center_lon - self._tile_to_lon(start_x + center_tile_x, zoom)) / (self._tile_to_lon(start_x + center_tile_x + 1, zoom) - self._tile_to_lon(start_x + center_tile_x, zoom))
        center_lat_in_tile = (self._tile_to_lat(start_y + center_tile_y, zoom) - center_lat) / (self._tile_to_lat(start_y + center_tile_y, zoom) - self._tile_to_lat(start_y + center_tile_y + 1, zoom))
        
        # Calculate pixel position in composite
        center_pixel_x = int((center_tile_x + center_lon_in_tile) * self.tile_size)
        center_pixel_y = int((center_tile_y + center_lat_in_tile) * self.tile_size)
        
        # Calculate crop bounds centered on the center point, using the geographic-aware crop size
        crop_left = max(0, center_pixel_x - crop_width_needed // 2)
        crop_top = max(0, center_pixel_y - crop_height_needed // 2)
        crop_right = min(composite_width, crop_left + crop_width_needed)
        crop_bottom = min(composite_height, crop_top + crop_height_needed)
        
        # Adjust if we hit the edges
        if crop_right - crop_left < crop_width_needed:
            crop_width_needed = crop_right - crop_left
        if crop_bottom - crop_top < crop_height_needed:
            crop_height_needed = crop_bottom - crop_top
        
        # Crop to get the desired geographic area
        cropped = composite.crop((crop_left, crop_top, crop_right, crop_bottom))
        self.logger.debug(f"[Flight Tracker] Cropped size: {cropped.size} (wanted {crop_width_needed}x{crop_height_needed} pixels for {desired_miles_wide:.1f} miles)")
        
        # Now resize to display dimensions - this scales the geographic area to fit the display
        self.logger.debug(f"[Flight Tracker] Resizing from {cropped.size} to ({self.display_width}, {self.display_height})")
        cropped = cropped.resize((self.display_width, self.display_height), Image.Resampling.LANCZOS)
        
        # Apply fade effect
        if self.fade_intensity < 1.0:
            # Create a fade overlay
            fade_overlay = Image.new('RGB', (self.display_width, self.display_height), (0, 0, 0))
            cropped = Image.blend(cropped, fade_overlay, 1.0 - self.fade_intensity)
        
        # Apply brightness adjustment
        if self.map_brightness != 1.0:
            enhancer = ImageEnhance.Brightness(cropped)
            cropped = enhancer.enhance(self.map_brightness)
            self.logger.debug(f"[Flight Tracker] Applied brightness: {self.map_brightness}")
        
        # Apply contrast adjustment
        if self.map_contrast != 1.0:
            enhancer = ImageEnhance.Contrast(cropped)
            cropped = enhancer.enhance(self.map_contrast)
            self.logger.debug(f"[Flight Tracker] Applied contrast: {self.map_contrast}")
        
        # Apply saturation adjustment
        if self.map_saturation != 1.0:
            enhancer = ImageEnhance.Color(cropped)
            cropped = enhancer.enhance(self.map_saturation)
            self.logger.debug(f"[Flight Tracker] Applied saturation: {self.map_saturation}")
        
        # Cache the result against the size it was composed for -- but only
        # when every tile was present. The cache key is (centre, zoom, size),
        # all of which come from static config, so the invalidation above never
        # fires on its own: a composite stored with holes in it would be
        # returned unchanged for the rest of the session, and the prefetch
        # filling the tile cache would have no way to dislodge it. Leaving an
        # incomplete map uncached costs one recomposition per frame from
        # already-cached tiles, and only until the prefetch catches up -- and
        # at most once per _PARTIAL_BG_TTL_SECONDS while no missing tile has
        # arrived (_reusable_partial_bg).
        if deferred_tiles or failed_tiles:
            self.logger.debug(
                "[Flight Tracker] Composed a partial map (%d deferred, %d failed) "
                "- not caching it so it recomposes once the tiles arrive",
                len(deferred_tiles), len(failed_tiles))
            self._partial_map_bg = _PartialBackground(
                key=(current_center, zoom, current_size), made=time.monotonic(),
                missing=tuple(deferred_tiles + failed_tiles), zoom=zoom, image=cropped)
        else:
            self.cached_map_bgs[current_size] = cropped
            self.last_map_center = current_center
            self.last_map_zoom = zoom
            self._partial_map_bg = None
        
        # Calculate the geographic height coverage
        desired_miles_high = crop_height_needed / pixels_per_mile_at_zoom
        
        # Log the final map configuration
        self.logger.debug(f"[Flight Tracker] Generated map background with {tiles_fetched} tiles at zoom {zoom}")
        self.logger.info(f"[Flight Tracker] Center: ({center_lat:.4f}, {center_lon:.4f}), Radius: {self.map_radius_miles}mi, Effective: {effective_radius:.2f}mi (zoom_factor: {self.zoom_factor})")
        self.logger.debug(f"[Flight Tracker] Tile coverage: {tiles_x}x{tiles_y}, Crop: ({crop_left},{crop_top})-({crop_right},{crop_bottom})")
        self.logger.debug(f"[Flight Tracker] Map displays {desired_miles_wide:.1f} miles wide x {desired_miles_high:.1f} miles high (no stretching)")
        self.logger.debug(f"[Flight Tracker] Native tile scale: {pixels_per_mile_at_zoom:.3f} pixels/mile, cropped {crop_width_needed}x{crop_height_needed} pixels, scaled to {self.display_width}x{self.display_height}")
        
        # Debug aid, off unless debug logging is on. This used to run
        # unconditionally, writing both PNGs on every composite: measured on a
        # live rig at 5.36 MB for the composite and 0.04 MB for the crop, five
        # composites in six hours -- about 108 MB a day written to an SD card
        # for files nothing reads. They also landed in the process's working
        # directory, which is the install root, where a pre-commit hook has
        # previously swept them into a commit.
        if self.logger.isEnabledFor(logging.DEBUG):
            debug_dir = getattr(self, "tile_cache_dir", None)
            if debug_dir is None:
                self.logger.debug(
                    "[Flight Tracker] No cache directory; skipping debug images")
            else:
                try:
                    composite_path = Path(debug_dir) / "debug_composite.png"
                    composite.save(composite_path)
                    cropped_path = Path(debug_dir) / "debug_cropped.png"
                    cropped.save(cropped_path)
                    self.logger.debug(
                        "[Flight Tracker] Saved debug images to: %s", debug_dir)
                except OSError as e:
                    self.logger.debug(
                        f"[Flight Tracker] Could not save debug images: {e}")
        
        return cropped
    
    def _reusable_partial_bg(self, key: tuple) -> Optional[Image.Image]:
        """The remembered partial composite for ``key`` (centre, zoom, size), if
        it is under _PARTIAL_BG_TTL_SECONDS old and none of its missing tiles
        has reached the cache since. Checked through _fetch_tile, cache only,
        which also re-queues each one still missing for the prefetch, as a
        recompose would have."""
        memo = getattr(self, '_partial_map_bg', None)
        if memo is None or memo.key != key:
            return None
        if time.monotonic() - memo.made >= _PARTIAL_BG_TTL_SECONDS:
            return None
        for x, y in memo.missing:
            if self._fetch_tile(x, y, memo.zoom, allow_network=False) is not None:
                return None
        return memo.image

    def _tile_to_lat(self, y: int, zoom: int) -> float:
        """Convert tile Y coordinate to latitude."""
        n = 2.0 ** zoom
        lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * y / n)))
        return math.degrees(lat_rad)
    
    def _tile_to_lon(self, x: int, zoom: int) -> float:
        """Convert tile X coordinate to longitude."""
        n = 2.0 ** zoom
        return x / n * 360.0 - 180.0
    
    def _is_visible(self, now: float) -> bool:
        """Whether the plugin has been on screen within _display_idle_threshold.

        display() marks the rotation; the Vegas ticker never calls it, so its
        requests for content mark that (_vegas_seen_at). Without the second,
        a board in Vegas mode ran as hidden and never fetched routes or flight
        plans for what it showed. (Weather is gated on the rotation alone: the
        ticker has no weather view.)
        """
        seen = max(getattr(self, '_last_displayed_time', 0.0),
                   getattr(self, '_vegas_seen_at', 0.0))
        return (now - seen) < getattr(self, '_display_idle_threshold', 30.0)

    def _mark_vegas_seen(self) -> None:
        """The ticker asked for this plugin's content: it is on screen (_is_visible).

        Coming back from hidden, FR24 enrichment is due at the next update(),
        as display() makes it for the rotation, rather than a full refresh
        interval later.
        """
        now = time.time()
        if getattr(self, 'fr24_enrichment', False) and not self._is_visible(now):
            self.last_fr24_enrichment = 0.0
        self._vegas_seen_at = now

    # No get_update_interval() hook, deliberately. The manifest's 5s is already
    # the fastest the core will call update() (it clamps any plugin-requested
    # interval to 5s or more), so a hook could only slow the cycle -- and each
    # cycle also services FR24 detail fetches, METAR steps and tile prefetch,
    # which must not wait on a long update_interval. update() throttles the
    # aircraft fetch itself, which is what update_interval and
    # live_update_interval control; values below 5 act as 5.
    def update(self) -> None:
        """Update aircraft data from the configured data source."""
        current_time = time.time()
        is_visible = self._is_visible(current_time)

        # Expire a timed-out live lock here too, mirroring _evaluate_proximity()'s
        # release. The render path normally advances the state machine, but if the
        # plugin stops rendering while a flight is locked, _evaluate_proximity()
        # never runs and the lock would otherwise pin fetching at the live cadence
        # forever.
        if (self._lock_icao is not None
                and current_time - self._lock_start >= self.proximity_duration):
            self._lock_icao = None
            self._cooldown_until = current_time + self.proximity_cooldown

        # Fetch faster while a flight is actively locked on so the overhead view's
        # altitude/distance stay current; fall back to update_interval when idle.
        fetch_interval = self.live_update_interval if self._lock_icao is not None else self.update_interval

        # The map is published as soon as the aircraft are in, ahead of the
        # enrichment and FR24 detail fetches here and the flight-plan, METAR
        # and tile work below: those are network calls that can take seconds,
        # and none of them changes what the map draws. The finally publishes
        # whatever the dicts hold even when a step raises, so a failing step
        # cannot freeze the map (before the snapshot it drew them live).
        try:
            if current_time - self.last_fetch >= fetch_interval:
                self.last_fetch = current_time

                if self.data_source == 'flightradar24':
                    self.logger.debug("[Flight Tracker] Fetching aircraft data from FlightRadar24%s",
                                      "" if is_visible else " (background)")
                    self._update_from_fr24()
                    self._publish_map_snapshot_safely()
                    self.logger.debug(f"[Flight Tracker] Currently tracking {len(self.aircraft_data)} aircraft")
                elif self.data_source in ('adsbfi', 'adsblol', 'opensky'):
                    self.logger.debug("[Flight Tracker] Fetching aircraft data from %s%s",
                                      self.data_source, "" if is_visible else " (background)")
                    self._update_from_fetcher()
                    self._publish_map_snapshot_safely()
                    self.logger.debug(f"[Flight Tracker] Currently tracking {len(self.aircraft_data)} aircraft")
                    if self.fr24_enrichment and is_visible:
                        self._maybe_refresh_fr24_enrichment()
                    if is_visible:
                        self._queue_interesting_callsigns()
                    else:
                        self.pending_fr24_details.clear()
                        self.pending_flight_plans.clear()
                    self._enrich_from_offline_db()
                else:
                    self.logger.debug("[Flight Tracker] Fetching aircraft data from %s%s",
                                      self.skyaware_url, "" if is_visible else " (background)")
                    data = self._fetch_aircraft_data()
                    if data:
                        self.logger.debug("[Flight Tracker] Received data, processing aircraft...")
                        # A fallback payload is the last good one, received earlier:
                        # its receipt and lag are the ones recorded with it.
                        if data is getattr(self, '_last_raw_payload', None):
                            received_mono = getattr(self, '_last_raw_payload_mono', None)
                            lag = getattr(self, '_last_raw_payload_lag', 0.0)
                        else:
                            received_mono, lag = None, 0.0
                        self._process_aircraft_data(data, received_mono=received_mono, lag=lag)
                        self._publish_map_snapshot_safely()
                        self.logger.debug(f"[Flight Tracker] Currently tracking {len(self.aircraft_data)} aircraft")
                        # Queue interesting callsigns for background FlightAware fetching
                        if is_visible:
                            self._queue_interesting_callsigns()
                        else:
                            self.pending_fr24_details.clear()
                            self.pending_flight_plans.clear()
                    else:
                        self.logger.warning("[Flight Tracker] No data received from SkyAware")

                    # FR24 enrichment for SkyAware users — only when on screen
                    if self.fr24_enrichment and is_visible:
                        self._maybe_refresh_fr24_enrichment()

                    # Enrich remaining aircraft with offline DB (aircraft type)
                    self._enrich_from_offline_db()

                self.last_update = current_time

            # Background FR24 detail fetches (airline name, timing, airport positions) — only when on screen
            if (self.data_source == 'flightradar24' or self.fr24_enrichment) and is_visible:
                self._background_fetch_fr24_details()
            elif not is_visible:
                self.pending_fr24_details.clear()
        finally:
            # On a cycle without a fetch too; it stores nothing unless the
            # drawing changed (an aircraft aging out is held: see held_from).
            self._publish_map_snapshot_safely()

        # Background service for FlightAware flight plan data (SkyAware mode, no FR24 enrichment) — only when on screen
        if (self.data_source == 'skyaware' and
                not self.fr24_enrichment and
                self.background_service_enabled and
                is_visible and
                current_time - self.last_background_fetch >= self.background_fetch_interval):
            self.logger.info("[Flight Tracker] Running background service for flight plans")
            self._background_fetch_flight_plans()
            self.last_background_fetch = current_time

        # Update tracked flights (FR-02)
        if self.tracked_flights_cfg and current_time - self._last_tracked_update >= 60:
            self._update_tracked_flights()
            self._last_tracked_update = current_time

        # Airport weather (METAR/TAF/PIREP/SIGMET): serviced incrementally — at most
        # one HTTP request per cycle (see _service_metar) — and only while on screen,
        # so a slow or failing weather request can never stall the aircraft loop for
        # more than a single request. On screen in the rotation, that is: the
        # weather pages are display()'s alone, the Vegas ticker has no view of them.
        if (self.metar_enabled and self.metar_airports
                and (current_time - self._last_displayed_time) < self._display_idle_threshold):
            self._service_metar(current_time)

        # The render path never waits on the network for a tile; anything it
        # went without is fetched here instead, on the update worker.
        try:
            self._prefetch_map_tiles()
        except Exception as e:  # pylint: disable=broad-except
            self.logger.warning("[Flight Tracker] Tile prefetch failed: %s", e)

    def _service_metar(self, now: float) -> None:
        """Drive the weather refresh incrementally: refill a small work queue when the
        refresh interval elapses, then run at most one fetch step per cycle. This keeps
        the per-cycle cost to a single request even with many airports + PIREP/SIGMET,
        so a slow or failed weather fetch can't stall the aircraft loop (mirrors the
        bounded-per-cycle approach of _background_fetch_fr24_details)."""
        if not self._metar_work and now - self._last_metar_fetch >= self.metar_update_interval:
            self._last_metar_fetch = now
            self._metar_work = self._build_metar_work()
        if self._metar_work:
            self._run_metar_step(self._metar_work.pop(0))

    def _build_metar_work(self) -> list:
        """Build the ordered fetch steps for one refresh pass: the batched METAR/TAF
        first, then one PIREP step per airport (if enabled), then SIGMET (if enabled).
        Also clears data for any page type that is now disabled so it doesn't linger."""
        work = ['weather']
        if self.metar_show_pirep:
            work += [('pirep', icao) for icao in self.metar_airports]
        else:
            self._pirep_data = {}
        if self.metar_show_sigmet:
            work.append('sigmet')
        else:
            self._sigmet_data = []
        return work

    def _run_metar_step(self, step) -> None:
        """Execute one queued weather fetch step. The fetcher is cache-backed and
        already never raises; this extra guard means one bad step can't break the
        update loop either."""
        if self._metar_fetcher is None:
            return
        try:
            if step == 'weather':
                self._metar_data = self._metar_fetcher.fetch_weather(self.metar_airports)
            elif step == 'sigmet':
                self._sigmet_data = self._metar_fetcher.fetch_sigmets()
            elif isinstance(step, tuple) and step[0] == 'pirep':
                icao = step[1]
                self._pirep_data[icao] = self._metar_fetcher.fetch_pireps(
                    icao, self.metar_pirep_distance_nm)
        except Exception:  # noqa: BLE001 - weather must never break the update loop
            self.logger.warning("[Flight Tracker] METAR fetch step %r failed", step, exc_info=True)

    def _update_tracked_flights(self) -> None:
        """Update tracked flight data from enrichment sources and live ADS-B."""
        from static_data import airports, cities

        for ident in self.tracked_flights_cfg[:3]:  # max 3 tracked flights
            ident_upper = ident.upper().strip()

            # Try to match against live ADS-B data first
            matched_ac = None
            for ac in self.aircraft_data.values():
                cs = (ac.get('callsign') or '').upper().strip()
                reg = (ac.get('registration') or '').upper().strip()
                if cs == ident_upper or reg == ident_upper:
                    matched_ac = ac
                    break

            # Get existing tracked flight or create new
            tf = self.tracked_flight_data.get(ident, TrackedFlight(identifier=ident))

            if matched_ac:
                tf.status = "AIRBORNE"
                tf.aircraft_state = matched_ac

                # Try to get route from the aircraft's enriched data
                if not tf.origin and matched_ac.get('origin'):
                    tf.origin = matched_ac['origin']
                if not tf.destination and matched_ac.get('destination'):
                    tf.destination = matched_ac['destination']

                # Compute progress from coordinates
                if tf.origin and tf.destination:
                    origin_coords = airports.coords(tf.origin)
                    dest_coords = airports.coords(tf.destination)
                    if origin_coords and dest_coords and matched_ac.get('lat') and matched_ac.get('lon'):
                        from utils import haversine_miles
                        total_dist = haversine_miles(origin_coords[0], origin_coords[1],
                                                     dest_coords[0], dest_coords[1])
                        remaining = haversine_miles(matched_ac['lat'], matched_ac['lon'],
                                                    dest_coords[0], dest_coords[1])
                        if total_dist > 0:
                            tf.progress_pct = max(0, min(100, (1 - remaining / total_dist) * 100))

                # City overfly
                if matched_ac.get('lat') and matched_ac.get('lon'):
                    city = cities.nearest_city(matched_ac['lat'], matched_ac['lon'])
                    if city:
                        tf.city_overfly = city

            elif tf.status != "LANDED":
                # Not found in live data — clear stale live fields
                tf.aircraft_state = None
                tf.progress_pct = None
                tf.city_overfly = ""
                if tf.status == "AIRBORNE":
                    tf.status = "UNKNOWN"
                # Try enrichment for route info
                try:
                    enriched = self._enrichment.lookup_tracked_flight(ident)
                    if enriched:
                        tf.status = enriched.status
                        if enriched.origin:
                            tf.origin = enriched.origin
                        if enriched.destination:
                            tf.destination = enriched.destination
                        if enriched.departure_time:
                            tf.departure_time = enriched.departure_time
                        if enriched.arrival_time:
                            tf.arrival_time = enriched.arrival_time
                except (requests.RequestException, KeyError, ValueError, TypeError) as e:
                    self.logger.warning(f"[Flight Tracker] Enrichment lookup failed for {ident}: {e}")

            tf.last_updated = time.time()
            self.tracked_flight_data[ident] = tf

    def _queue_interesting_callsigns(self):
        """Queue callsigns that are worth fetching flight plan data for, with priority."""
        # Sort aircraft by distance (closer = higher priority)
        sorted_aircraft = sorted(self.aircraft_data.values(), key=lambda a: a['distance_miles'])
        
        for aircraft in sorted_aircraft:
            callsign = aircraft['callsign']
            if self._is_callsign_worth_fetching(callsign):
                # Check if we already have cached data
                cache_key = f"flight_plan_{callsign}"
                if not self.cache_manager.get(cache_key, max_age=self.cache_ttl_seconds):
                    # Add priority based on distance and aircraft type
                    priority = 1 if aircraft['distance_miles'] < 5 else 2  # Closer aircraft get priority
                    self.pending_flight_plans.add((priority, callsign))
    
    def _background_fetch_flight_plans(self):
        """Fetch flight plan data in background to avoid blocking display."""
        if not self.pending_flight_plans:
            return
        
        self.logger.info(f"[Flight Tracker] Background fetching {len(self.pending_flight_plans)} flight plans")
        
        # Sort by priority (lower number = higher priority)
        sorted_plans = sorted(self.pending_flight_plans, key=lambda x: x[0])
        
        # Process a limited number of callsigns per background run
        max_per_run = min(self.max_background_calls_per_run, len(sorted_plans))
        plans_to_process = sorted_plans[:max_per_run]
        
        for priority, callsign in plans_to_process:
            if self._check_rate_limit():
                # Fetch flight plan data
                flight_plan = self._get_flight_plan_data(callsign)
                if flight_plan and flight_plan.get('origin') != 'Unknown':
                    self.logger.info(f"[Flight Tracker] Background fetched (priority {priority}): {callsign} -> {flight_plan['origin']}-{flight_plan['destination']}")
                
                self.pending_flight_plans.remove((priority, callsign))
            else:
                self.logger.warning(f"[Flight Tracker] Rate limit reached, deferring {len(self.pending_flight_plans)} callsigns")
                break
    
    def get_closest_aircraft(self) -> Optional[Dict]:
        """Get the closest aircraft to the center point."""
        if not self.aircraft_data:
            return None
        
        closest = min(self.aircraft_data.values(), key=lambda a: a['distance_miles'])
        return closest
    
    #: The views get_vegas_content() renders; any other mode falls through to stats.
    _VEGAS_VIEWS = ('map', 'overhead', 'area', 'flight_tracking', 'stats')

    def _resolve_vegas_mode(self) -> str:
        """The view Vegas shows: display_mode, with 'auto' resolved.

        get_vegas_content() and get_vegas_content_type() each resolved 'auto'
        on their own and disagreed: the type had no overhead case, so with a
        plane in the proximity radius it could call 'multi' (area cards) what
        the content returned as one overhead card. This is the content's order,
        since that is what is shown.
        """
        mode = self.display_mode
        if mode != 'auto':
            return mode if mode in self._VEGAS_VIEWS else 'stats'
        if any(tf.status == "AIRBORNE" for tf in self.tracked_flight_data.values()):
            return 'flight_tracking'
        _, prox_ac = (
            self._closest_in_radius() if self.proximity_enabled else (None, None)
        )
        if prox_ac is not None:
            return 'overhead'
        if self.anchor_airport and self._get_anchor_aircraft():
            return 'area'
        if self.aircraft_data:
            return 'map'
        return 'stats'

    def get_vegas_content_type(self) -> str:
        """Return Vegas scroll content type based on effective display mode.

        Area, stats, and flight_tracking modes produce multiple cards.
        Map and overhead are single static blocks.
        """
        if self._resolve_vegas_mode() in ('area', 'stats', 'flight_tracking'):
            return 'multi'
        return 'static'

    def get_vegas_content(self) -> Optional[List[Image.Image]]:
        """Return rendered frames for Vegas scroll mode.

        Map and overhead modes return a single image (static block).
        Area mode returns one full-screen card per aircraft for scrolling.
        Stats mode returns one image per stat card.
        Flight tracking returns one card per tracked flight.
        """
        self._mark_vegas_seen()  # on screen, for update(); see _is_visible
        try:
            mode = self._resolve_vegas_mode()

            if mode == 'map':
                # Shared with _display_map so the ticker gets the same map the
                # rotation does — trails, centre marker and aircraft count
                # included. This used to be a cut-down copy that omitted all
                # three.
                return [self._render_map_image()]

            if mode == 'overhead':
                # Render the proximity aircraft from the full pool (independent of
                # map_radius_miles); falls back to the closest mapped aircraft when
                # proximity is disabled or nothing is in the proximity radius.
                _, overhead_ac = (
                    self._closest_in_radius() if self.proximity_enabled else (None, None)
                )
                self._active_overhead_aircraft = overhead_ac
                try:
                    self._display_overhead(force_clear=False)
                    captured = self.display_manager.image
                finally:
                    self._active_overhead_aircraft = None
                if captured is not None:
                    return [captured.copy()]
                return None

            if mode == 'area':
                # One full-screen card per aircraft — scrolls individually in Vegas
                if self.anchor_airport:
                    anchor_list = self._get_anchor_aircraft()
                    other_list = [ac for ac in self._get_filtered_sorted_aircraft()
                                 if ac['icao'] not in {a['icao'] for a in anchor_list}]
                    aircraft_list = anchor_list + other_list
                else:
                    aircraft_list = self._get_filtered_sorted_aircraft()

                aircraft_list = aircraft_list[:self.max_aircraft]
                total = len(aircraft_list)
                images = []
                for i, ac in enumerate(aircraft_list):
                    img = self._renderer.render_area_card_image(ac, index=i, total_count=total)
                    images.append(img)
                return images if images else None

            if mode == 'flight_tracking':
                # One card per tracked flight
                images = []
                for tf in self.tracked_flight_data.values():
                    self._renderer.render_flight_tracking(tf)
                    captured = self.display_manager.image
                    if captured is not None:
                        images.append(captured.copy())
                return images if images else None

            # Stats mode — one card per stat slot
            images = []
            saved_stat = self.current_stat
            saved_time = self.last_stat_change
            num_stats = 3 + (2 if self.flight_records_enabled else 0)
            for slot in range(num_stats):
                self.current_stat = slot
                self.last_stat_change = time.time()
                try:
                    self._display_stats(force_clear=False)
                    captured = self.display_manager.image
                    if captured is not None:
                        images.append(captured.copy())
                except Exception as e:
                    self.logger.debug(f"[Flight Tracker] Failed to render stat slot {slot}: {e}", exc_info=True)
            self.current_stat = saved_stat
            self.last_stat_change = saved_time
            return images if images else None

        except Exception as e:
            self.logger.warning(f"[Flight Tracker] get_vegas_content() failed: {e}")
            return None

    def get_vegas_elements(self) -> Optional[list]:
        """The map as one live Vegas element whose aircraft glide between polls.

        Only with map_glide on, on a core with live elements (3.8.0), and when
        the ticker would show the map; otherwise None, and the ticker uses
        get_vegas_content() as before. The core calls this under the plugin
        lock after every update(), told its render width. The map is drawn
        through the normal path at the current time, remembering the
        background it used for redraw_vegas_element(), which runs without the
        lock and so must not touch the tile cache. Its width is the render
        width, never the data's: the ticker refuses a redraw of another width.
        """
        self._mark_vegas_seen()  # on screen, for update(); see _is_visible
        if VegasElement is None or not getattr(self, 'map_glide', False):
            return None
        try:
            if self._resolve_vegas_mode() != 'map':
                return None
            snap = self._current_map_snapshot()
            image = self._render_map_image(at=time.monotonic(), keep_background=True)
            return [VegasElement(key=_VEGAS_KEY_MAP, image=image,
                                 version=(snap.seq, image.width, image.height),
                                 refresh_hz=float(self.map_glide_hz))]
        except Exception as e:  # pylint: disable=broad-except
            self.logger.warning("[Flight Tracker] get_vegas_elements() failed: %s", e)
            return None

    def redraw_vegas_element(self, key: str, width: int, height: int,
                             at: float) -> Optional[Image.Image]:
        """The gliding map at ``at`` (time.monotonic()), exactly width x height.

        Called by the ticker a few times a second WITHOUT the plugin lock, so
        update() may be running meanwhile. It reads two attributes, each
        replaced in a single store: the published MapSnapshot (never
        aircraft_data, which update() edits in place) and the background the
        last locked render used (never the tile cache or the network). With
        no background remembered at this size, or one drawn for another view,
        it returns None -- nothing to redraw this tick -- until the next
        locked render. Never raises.
        """
        try:
            if key != _VEGAS_KEY_MAP:
                return None
            remembered = getattr(self, '_glide_bg', None)
            snap = getattr(self, '_map_snapshot', None)
            if remembered is None or snap is None:
                return None
            if (remembered.width, remembered.height) != (width, height):
                return None
            if self._map_view(snap) != self._map_view(remembered.snap):
                return None
            img = self._map_layer(snap, width, height, remembered.image)
            self._draw_heads(img, snap, at=at)
            return img
        except Exception as e:  # pylint: disable=broad-except
            # Up to a few times a second: say so once, then quietly.
            if not getattr(self, '_glide_redraw_warned', False):
                self._glide_redraw_warned = True
                self.logger.warning("[Flight Tracker] Vegas map redraw failed: %s", e, exc_info=True)
            else:
                self.logger.debug("[Flight Tracker] Vegas map redraw failed: %s", e)
            return None

    def display(self, force_clear: bool = False, *, display_mode: Optional[str] = None) -> bool:
        """Display flight tracker content based on the active slot.

        Supports modes: map, overhead, stats, area, flight_tracking, auto.

        The ``display_mode`` parameter is the framework's active slot name. It is
        resolved to an internal view via ``_GRANULAR_MODES`` (per-view rotation +
        the live overhead slot); the bare legacy ``flight_tracker`` slot falls back
        to the configured ``display_mode``.

        Returns ``True`` when content was rendered and ``False`` when there is
        nothing to show for the active slot, so the framework skips to the next
        mode instead of dwelling on a blank screen.
        """
        now = time.time()
        was_hidden = (now - self._last_displayed_time) > self._display_idle_threshold
        self._last_displayed_time = now
        if was_hidden and self.fr24_enrichment:
            self.last_fr24_enrichment = 0.0

        aircraft_count = len(self.aircraft_data)

        # Resolve which internal view to render from the framework's slot name.
        # Granular slots (flight_tracker_map/_stats/_area/_flight_tracking/_live)
        # map directly to a view; the bare legacy 'flight_tracker' slot falls back
        # to the configured display_mode (auto/map/stats/...).
        granular_view = self._GRANULAR_MODES.get(display_mode)

        self.logger.debug(
            "[Flight Tracker] display() called: configured_mode=%s, framework_mode=%s, granular=%s, aircraft=%s",
            self.display_mode, display_mode, granular_view, aircraft_count,
        )

        if granular_view is not None:
            mode = granular_view
            if mode == 'overhead':
                # Live slot: only render while a flight is locked on. Show that
                # specific flight (not whatever is currently closest) for its window.
                if not self._evaluate_proximity():
                    return False
                self._active_overhead_aircraft = self._lock_aircraft
            elif not self._view_has_content(mode):
                # Enabled-but-empty rotation slot — skip so the rotation advances
                # instead of dwelling on a blank screen.
                return False
        elif display_mode and display_mode != 'flight_tracker':
            # Unknown slot (e.g. the plugin-id fallback when no rotation views are
            # selected) — nothing to show.
            return False
        else:
            # Legacy single-slot behavior: choose the view from display_mode.
            mode = self.display_mode
            if mode == 'auto':
                # Priority interrupts — always show these immediately
                has_airborne_tracked = any(
                    tf.status == "AIRBORNE" for tf in self.tracked_flight_data.values()
                )
                _, prox_ac = (
                    self._closest_in_radius() if self.proximity_enabled else (None, None)
                )
                if has_airborne_tracked:
                    mode = 'flight_tracking'
                elif prox_ac is not None:
                    mode = 'overhead'
                    # Render the proximity aircraft itself (from the full pool), not
                    # whatever the map-radius-limited get_closest_aircraft() returns.
                    self._active_overhead_aircraft = prox_ac
                else:
                    # Rotate through available modes
                    auto_modes = []
                    if self.aircraft_data:
                        auto_modes.append('map')
                        auto_modes.append('area')
                    if self.all_aircraft_data or self.aircraft_data:
                        auto_modes.append('stats')
                    if not auto_modes:
                        auto_modes = ['stats']

                    now = time.time()
                    if now - self._auto_mode_last_change >= self._auto_rotate_interval:
                        self._auto_mode_index = (self._auto_mode_index + 1) % len(auto_modes)
                        self._auto_mode_last_change = now

                    mode = auto_modes[self._auto_mode_index % len(auto_modes)]

                self.logger.debug(
                    "[Flight Tracker] Auto mode selection: chosen_mode=%s (aircraft=%s)",
                    mode, aircraft_count,
                )
            else:
                self.logger.debug("[Flight Tracker] Manual mode selection: chosen_mode=%s", mode)

        # Fired on every display() call -- 627 lines an hour on a measured rig.
        # A mode change is worth knowing; the same mode again is not.
        if mode != getattr(self, '_last_logged_display_mode', None):
            self._last_logged_display_mode = mode
            self.logger.info(
                "[Flight Tracker] display(): mode=%s, aircraft=%d", mode, aircraft_count)
        else:
            self.logger.debug(
                "[Flight Tracker] display(): mode=%s, aircraft=%d", mode, aircraft_count)

        # Route to appropriate display method
        try:
            if mode == 'map':
                self._display_map(force_clear)
            elif mode == 'overhead':
                self._display_overhead(force_clear)
            elif mode == 'stats':
                self._display_stats(force_clear)
            elif mode == 'area':
                self._display_area(force_clear)
            elif mode == 'flight_tracking':
                self._display_flight_tracking(force_clear)
            elif mode == 'metar':
                self._display_metar(force_clear)
            else:
                self.logger.warning(f"Unknown display_mode: {mode!r}, using map")
                self._display_map(force_clear)
        except Exception:
            self.logger.exception("[Flight Tracker] display() error in mode %s", mode)
            try:
                self._renderer.render_error(f"ERR:{mode}")
            except Exception:
                self.logger.exception("[Flight Tracker] Failed to render error fallback")
        finally:
            # Clear the transient overhead override regardless of how rendering went.
            self._active_overhead_aircraft = None

        return True


    # -------------------------------------------------------------------------
    # New display modes (delegated to renderer.py)
    # -------------------------------------------------------------------------

    def _get_filtered_sorted_aircraft(self) -> list:
        """Get aircraft list filtered by altitude/category and sorted by distance."""
        aircraft_list = list(self.aircraft_data.values())

        # Altitude filter
        if self.min_altitude_ft > 0 or self.max_altitude_ft > 0:
            def alt_in_range(ac):
                alt = ac.get('altitude', 0) or 0
                if self.min_altitude_ft > 0 and alt < self.min_altitude_ft:
                    return False
                if self.max_altitude_ft > 0 and alt > self.max_altitude_ft:
                    return False
                return True
            aircraft_list = [ac for ac in aircraft_list if alt_in_range(ac)]

        # Category filter
        if self.aircraft_categories:
            cats = set(c.upper() for c in self.aircraft_categories)
            aircraft_list = [ac for ac in aircraft_list if ac.get('category', '').upper() in cats]

        # Sort by distance (nearest first)
        aircraft_list.sort(key=lambda ac: ac.get('distance_miles', 999))

        return aircraft_list

    def _trim_trail(self, icao: str) -> None:
        """Keep the last trail_length positions. With trail_length 0 (the
        schema's minimum) the slice [-0:] kept the whole trail -- unlimited,
        the opposite of what 0 asks for."""
        keep = max(0, int(self.trail_length or 0))
        trail = self.aircraft_trails.get(icao)
        if trail is not None and len(trail) > keep:
            self.aircraft_trails[icao] = trail[len(trail) - keep:] if keep else []

    def _get_anchor_aircraft(self) -> list:
        """Get aircraft matching the anchor airport as origin or destination."""
        if not self.anchor_airport:
            return []
        anchor = self._anchor_codes()
        matches = []
        for ac in self.aircraft_data.values():
            origin = (ac.get('origin') or '').upper()
            dest = (ac.get('destination') or '').upper()
            if origin in anchor or dest in anchor:
                ac_copy = dict(ac)
                if dest in anchor:
                    ac_copy['_anchor_arrival'] = True
                elif origin in anchor:
                    ac_copy['_anchor_departure'] = True
                matches.append(ac_copy)
        return matches

    def _anchor_codes(self) -> set:
        """The anchor airport under both of its codes.

        Routes arrive as IATA from FR24 enrichment (on by default) and as ICAO
        from the adsb.fi/adsb.lol route lookup, so an anchor entered one way
        never matched the other: "KTPA" found nothing on FR24 data and "TPA"
        nothing on adsbnet data. The bundled airport table maps between them.
        """
        code = str(self.anchor_airport or '').strip().upper()
        if getattr(self, '_anchor_codes_for', None) != code:
            codes = {code} if code else set()
            try:
                from static_data import airports as _airports
                ap = _airports.by_icao(code) or _airports.by_iata(code)
            except Exception:
                ap = None
            if ap:
                codes.update(str(ap.get(k) or '').upper() for k in ('icao', 'iata'))
            codes.discard('')
            self._anchor_codes_for, self._anchor_code_set = code, codes
        return self._anchor_code_set

    def _display_area(self, force_clear: bool = False) -> None:
        """Display area mode: one aircraft per full display, cycling through them."""
        if force_clear:
            self.display_manager.clear()

        # Get filtered + sorted aircraft
        if self.anchor_airport:
            anchor_list = self._get_anchor_aircraft()
            other_list = [ac for ac in self._get_filtered_sorted_aircraft()
                         if ac['icao'] not in {a['icao'] for a in anchor_list}]
            aircraft_list = anchor_list + other_list
        else:
            aircraft_list = self._get_filtered_sorted_aircraft()

        total_count = len(aircraft_list)
        if total_count == 0:
            self._renderer.render_error("No Aircraft")
            return

        # Limit to max_aircraft
        aircraft_list = aircraft_list[:self.max_aircraft]
        total_display = len(aircraft_list)

        # Cycle through one aircraft at a time every 5 seconds
        now = time.time()
        if now - self._area_last_page_change >= 5.0:
            self._area_page = (self._area_page + 1) % total_display
            self._area_last_page_change = now

        idx = self._area_page % total_display
        self._renderer.render_area_card(
            aircraft=aircraft_list[idx],
            index=idx,
            total_count=total_count,
        )

    def _display_flight_tracking(self, force_clear: bool = False) -> None:
        """Display flight tracking mode: detailed view of tracked flights."""
        if force_clear:
            self.display_manager.clear()

        if not self.tracked_flight_data:
            self._renderer.render_error("No Tracked Flights")
            return

        # Cycle through tracked flights every 10 seconds
        tracked_list = list(self.tracked_flight_data.values())
        now = time.time()
        if now - self._tracking_last_change >= 10.0:
            self._tracking_index = (self._tracking_index + 1) % len(tracked_list)
            self._tracking_last_change = now

        idx = self._tracking_index % len(tracked_list)
        self._renderer.render_flight_tracking(tracked_list[idx])

    # -------------------------------------------------------------------------
    # Map snapshot: what the map draws, frozen (see data_model.MapSnapshot)
    # -------------------------------------------------------------------------

    def _map_geometry(self) -> Dict[str, Any]:
        """The settings the map is drawn with, as MapSnapshot fields."""
        return {
            'center_lat': self.center_lat,
            'center_lon': self.center_lon,
            'map_radius_miles': self.map_radius_miles,
            'zoom_factor': self.zoom_factor,
            'show_trails': self.show_trails,
        }

    def _publish_map_snapshot(self, geometry_only: bool = False) -> None:
        """Publish what the map should draw now, in one attribute store.

        __init__ calls this for the empty sky and update() as soon as each
        poll's aircraft are in (and again after the rest of its aircraft
        work, which stores nothing when nothing changed). on_config_change() calls
        it with ``geometry_only``, which puts the new view into the last
        snapshot instead of re-reading aircraft_data, so it can never catch a
        poll half-applied. seq rises only when the drawing would change;
        otherwise the published snapshot, and every projection cached against
        it, stays.
        """
        lock = getattr(self, '_map_snapshot_lock', None) or threading.Lock()
        with lock:
            prev = getattr(self, '_map_snapshot', None)
            seq = (prev.seq if prev is not None else 0) + 1
            now_mono = time.monotonic()
            if geometry_only:
                if prev is None:
                    return  # nothing published yet; the next update() will
                # The aircraft, and their corrections, stay as they were.
                snap = dataclasses.replace(prev, seq=seq, **self._map_geometry())
            else:
                # A report that aged out while unchanged keeps the motion it was
                # drawn with, so its dot holds instead of jumping back -- and,
                # being the same drawing, publishes nothing.
                snap = MapSnapshot.build(seq, self.aircraft_data, self.aircraft_trails,
                                         now_mono=now_mono,
                                         **self._map_geometry()).held_from(prev)
            if prev is not None and snap.draw_key() == prev.draw_key():
                return
            if not geometry_only:
                # Where the last snapshot was gliding each aircraft, so the
                # gliding map eases to the new report rather than jumping.
                snap = snap.with_corrections(prev, now_mono)
            self._map_snapshot = snap

    def _publish_map_snapshot_safely(self) -> None:
        """_publish_map_snapshot() for update(): a failure keeps the last
        snapshot on screen rather than failing the update."""
        try:
            self._publish_map_snapshot()
        except Exception as e:  # pylint: disable=broad-except
            self.logger.warning("[Flight Tracker] Could not publish the map snapshot: %s", e)

    def _current_map_snapshot(self) -> MapSnapshot:
        """The snapshot to draw: the published one, or a one-off until there is one.

        __init__ publishes one, so a real tracker always has it. The one-off
        is for a tracker built without __init__ (a test's hand-built sky),
        which must still draw its data; it is never stored, so it could not
        overwrite a newer snapshot published meanwhile.
        """
        snap = getattr(self, '_map_snapshot', None)
        if snap is None:
            snap = MapSnapshot.build(0, self.aircraft_data, self.aircraft_trails,
                                     **self._map_geometry())
        return snap

    def _map_projection(self, snap: MapSnapshot, width: int, height: int) -> _MapProjection:
        """Every point of ``snap`` projected at width x height, computed once.

        The snapshot fixes the centre, radius and positions and the size fixes
        the rest, so the answer cannot change until one of them does, while
        the map may be redrawn several times a second. Keyed on the snapshot
        object itself: seq is 0 for every one-off snapshot.
        """
        cache = getattr(self, '_map_projection_cache', None)
        if cache is None:
            cache = self._map_projection_cache = {}
        key = (width, height)
        hit = cache.get(key)
        if hit is not None and hit[0] is snap:
            return hit[1]

        effective_radius = snap.map_radius_miles / snap.zoom_factor

        def project(lat, lon):
            return self._project_to_pixel(lat, lon, snap.center_lat, snap.center_lon,
                                          effective_radius, width, height)

        exact = tuple(
            self._project_exact(ac.lat, ac.lon, snap.center_lat, snap.center_lon,
                                effective_radius, width, height)[:2]
            for ac in snap.aircraft)
        # Trails are only drawn with show_trails on; don't project them otherwise.
        trails = tuple(
            tuple(pixel for pixel in (project(lat, lon) for lat, lon in ac.trail) if pixel)
            if snap.show_trails else ()
            for ac in snap.aircraft)

        def fade(base_color, count):
            # Dim to bright towards the head: segment i of a trail of count points.
            colors = []
            for i in range(count - 1):
                alpha = int(255 * (i + 1) / count)
                colors.append(tuple(int(c * alpha / 255) for c in base_color))
            return tuple(colors)

        projection = _MapProjection(
            centre=project(snap.center_lat, snap.center_lon),
            heads=tuple(project(ac.lat, ac.lon) for ac in snap.aircraft),
            trails=trails,
            exact=exact,
            pixels_per_mile=width / (effective_radius * 2),
            trail_colors=tuple(fade(ac.color, len(pixels))
                               for ac, pixels in zip(snap.aircraft, trails)),
        )
        if len(cache) >= _MAX_MAP_PROJECTIONS:
            cache.clear()
        cache[key] = (snap, projection)
        return projection

    @staticmethod
    def _map_view(snap: MapSnapshot) -> tuple:
        """What a snapshot's tile background depends on: where, and how far out."""
        return (snap.center_lat, snap.center_lon, snap.map_radius_miles, snap.zoom_factor)

    # -------------------------------------------------------------------------
    # Original display modes (kept in manager.py for backward compatibility)
    # -------------------------------------------------------------------------

    def _render_map_image(self, at: Optional[float] = None, *,
                          keep_background: bool = False) -> Image.Image:
        """Render the flight map: background, centre marker, trails, aircraft, count.

        The single source of truth for the map view, shared by ``_display_map``
        and ``get_vegas_content``. Vegas used to reimplement a cut-down version
        of this, which drifted: it drew only the background and the aircraft
        dots, so trails, the centre position marker and the aircraft count were
        all silently missing from the ticker even with ``show_trails`` enabled.

        Sizing comes from ``display_width``/``display_height``, which are
        properties over ``matrix``. Vegas narrows the display manager while it
        requests content, so the projection scales to whatever width the
        ticker asked for without any extra plumbing.

        Everything drawn comes from the published MapSnapshot -- never from
        aircraft_data or aircraft_trails, which update() edits in place --
        as ``_map_layer`` (what stays put) under ``_draw_heads`` (the
        aircraft and their trails). ``at`` goes to ``_draw_heads``; None
        draws the last reported positions.

        ``keep_background`` (the locked Vegas render) remembers the
        background and snapshot used, for the lock-free redraw
        (redraw_vegas_element), which may not read the tile cache itself.

        Returns:
            The composed map as a new RGB image at the current display size
        """
        snap = self._current_map_snapshot()
        width, height = self.display_width, self.display_height
        # Render path: cache only. update() prefetches on the worker thread.
        map_bg = self._get_map_background(snap.center_lat, snap.center_lon,
                                          allow_network=False)
        img = self._map_layer(snap, width, height, map_bg)
        self._draw_heads(img, snap, at=at)
        if keep_background:
            # One store: the redraw reads it without the lock.
            self._glide_bg = _GlideBackground(width, height, snap, map_bg)
        return img

    def _map_layer(self, snap: MapSnapshot, width: int, height: int,
                   background: Optional[Image.Image] = None) -> Image.Image:
        """The map under the aircraft: background and centre marker.

        It depends on the snapshot and the size only, never on the time.
        ``background`` is the tile composite at this size, or None for solid
        black; it is handed in rather than fetched here so the render path's
        one tile lookup stays in _render_map_image, where it is cache-only.
        It is copied, never drawn on: the lock-free Vegas redraw reuses it.
        The trails are _draw_heads', since on the gliding map they end
        where each aircraft is drawn.
        """
        if background is not None and background.size == (width, height):
            img = background.copy()
        else:
            if background is not None:
                self.logger.debug("[Flight Tracker] Map background is %sx%s, not %sx%s; using solid background",
                                  background.size[0], background.size[1], width, height)
            else:
                self.logger.debug("[Flight Tracker] Map background unavailable; using solid background")
            img = Image.new('RGB', (width, height), (0, 0, 0))

        draw = ImageDraw.Draw(img)
        projection = self._map_projection(snap, width, height)

        # Draw center position marker (white dot at our lat/lon)
        if projection.centre:
            draw.point(projection.centre, fill=(255, 255, 255))

        return img

    def _draw_heads(self, img: Image.Image, snap: MapSnapshot,
                    at: Optional[float] = None) -> None:
        """Draw the trails, the aircraft dots and the count/icon onto ``img``, in place.

        ``at`` is the time.monotonic() the pixels are for. None draws every
        aircraft where its last report put it (the rotation, and Vegas without
        live elements). A time glides each aircraft there: see _glide_heads.
        """
        projection = self._map_projection(snap, img.size[0], img.size[1])
        draw = ImageDraw.Draw(img)
        draw.fontmode = "1"  # Pixel fonts on an LED panel: 1-bit text so every lit pixel is fully lit (no AA fringe).

        heads = projection.heads
        if at is not None:
            heads = self._glide_heads(snap, projection, img.size[0], img.size[1], at)

        # Draw aircraft trails if enabled, in aircraft_trails order as before,
        # and all before any head so the heads win.
        if snap.show_trails:
            for index in snap.trail_order:
                self._draw_trail(draw, projection, index, heads[index],
                                 snap.aircraft[index].color)

        # Draw aircraft
        for aircraft, pixel in zip(snap.aircraft, heads):
            if not pixel:
                continue

            # Brighten the plane colors by boosting RGB values. The snapshot
            # has already swapped a missing colour for white.
            color = tuple(min(255, int(c * 1.3)) for c in aircraft.color)

            # Draw single pixel for each aircraft
            draw.point(pixel, fill=color)

        # The aircraft count and icon, drawn once per count and size and pasted:
        # outlined text is most of a redraw's cost (~4.5 ms of ~8 on a Pi 4),
        # and the gliding map redraws several times a second.
        if len(snap.aircraft) > 0:
            offset, patch = self._count_overlay(len(snap.aircraft), img.size)
            img.paste(patch, offset, patch)

    def _count_overlay(self, count: int, size: Tuple[int, int]) -> Tuple[Tuple[int, int], Image.Image]:
        """(offset, RGBA patch) of the count and airplane icon, as _draw_heads draws them.

        Drawn on a transparent canvas with the same 1-bit, fully opaque calls
        the map used to make directly, so pasting it through its own alpha
        gives the same pixels. Memoised per count and size; the redraw thread
        may read it without the plugin's lock, so entries are only added
        (dict stores are atomic) and the memo is replaced, never cleared.
        """
        memo = getattr(self, '_count_overlays', None)
        if memo is None or len(memo) > 64:
            memo = self._count_overlays = {}
        key = (count, size, id(self.fonts['small']))
        cached = memo.get(key)
        if cached is not None:
            return cached
        canvas = Image.new('RGBA', size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        draw.fontmode = "1"
        info_text = f"{count}"
        self._draw_text_smart(draw, info_text, (2, 2), self.fonts['small'],
                              fill=(200, 200, 200), use_outline=False)
        # Get text width to position the airplane icon
        bbox = draw.textbbox((0, 0), info_text, font=self.fonts['small'])
        text_width = bbox[2] - bbox[0]
        # Draw airplane icon after the count (with 2px spacing)
        self._draw_airplane_icon(draw, 2 + text_width + 2, 2, color=(200, 200, 200))
        box = canvas.getbbox() or (0, 0, 1, 1)
        cached = ((box[0], box[1]), canvas.crop(box))
        memo[key] = cached
        return cached

    @staticmethod
    def _draw_trail(draw: ImageDraw.ImageDraw, projection: _MapProjection, index: int,
                    head: Optional[Tuple[int, int]], base_color: Tuple[int, ...]) -> None:
        """Aircraft ``index``'s trail, fading from dim to bright towards its head.

        A trail ends on the report, so when the gliding map draws the dot
        somewhere else that end moves to the dot, and the trail runs up to it
        and stops there. A poll can ease a dot in from behind its report, so
        trail points it has not reached yet (ahead of it along the trail's
        last direction) are left out rather than drawn in front of it. Where
        the dot is on its report this is exactly the ordinary trail. One that
        does not end on the report (off screen, or a trail that missed it) is
        joined to a moved dot instead, at full brightness.
        """
        pixels = projection.trails[index]
        colors = projection.trail_colors[index]
        report = projection.heads[index]
        moved = head is not None and head != report
        ends_on_report = bool(pixels) and pixels[-1] == report
        if moved and ends_on_report:
            kept = list(pixels[:-1])
            # The way the trail was going into the report (repeats skipped:
            # a report that stopped moving is appended again every poll).
            before = next((p for p in reversed(kept) if p != report), None)
            if before is not None:
                dx, dy = report[0] - before[0], report[1] - before[1]
                while kept and (kept[-1][0] - head[0]) * dx + (kept[-1][1] - head[1]) * dy > 0:
                    kept.pop()
            pixels = tuple(kept) + (head,)
        for i in range(len(pixels) - 1):
            draw.line([pixels[i], pixels[i + 1]], fill=colors[i], width=1)
        if moved and pixels and not ends_on_report:
            draw.line([pixels[-1], head], fill=tuple(int(c) for c in base_color), width=1)

    def _glide_heads(self, snap: MapSnapshot, projection: _MapProjection, width: int,
                     height: int, at: float) -> Tuple[Optional[Tuple[int, int]], ...]:
        """Each aircraft's pixel at ``at``, indexed like snap.aircraft; None off-screen.

        The unrounded projection of the report, plus dead reckoning
        (MapAircraft.glide_miles) and what is left of the snapshot's
        correction, in miles scaled by the projection's pixels per mile (the
        map has one scale on both axes). A correction wider than
        _GLIDE_SNAP_PX at this size is a real change of position, not jitter,
        and is not eased: the dot goes there at once. Truncated to whole
        pixels as the projection is, so an aircraft carried on by nothing is
        drawn exactly where it always was.
        """
        ppm = projection.pixels_per_mile
        heads = []
        for index, aircraft in enumerate(snap.aircraft):
            east, north = aircraft.glide_miles(at)
            if index < len(snap.corrections) and \
                    math.hypot(*snap.corrections[index]) * ppm <= _GLIDE_SNAP_PX:
                corr_east, corr_north = snap.eased_correction(index, at)
                east, north = east + corr_east, north + corr_north
            x, y = projection.exact[index]
            x_pixel = int(x + east * ppm)
            y_pixel = int(y - north * ppm)      # screen y grows southwards
            heads.append((x_pixel, y_pixel)
                         if 0 <= x_pixel < width and 0 <= y_pixel < height else None)
        return tuple(heads)

    def _display_map(self, force_clear: bool = False) -> None:
        """Display the flight map with aircraft and geographical background."""
        if force_clear:
            self.display_manager.clear()

        # Display the image
        self.display_manager.image = self._render_map_image()
        self.display_manager.update_display()
    
    def _display_overhead(self, force_clear: bool = False) -> None:
        """Display the overhead 'card' for the closest aircraft.

        Rendering lives in ``FlightRenderer.render_overhead`` (the modern view
        home, shared style with the area/stats cards). This wrapper keeps the
        live-preempt latch logic and feeds the renderer the manager-derived
        progress/delay fields. Used by both the ``flight_tracker_live`` preempt
        slot and the legacy ``display_mode: "overhead"``.
        """
        if force_clear:
            self.display_manager.clear()

        # During a live proximity alert, keep showing the latched aircraft (the
        # one that triggered the alert) even if it just dropped out of range.
        closest = self._active_overhead_aircraft or self.get_closest_aircraft()
        if not closest:
            self._renderer.render_error("No Aircraft")
            return

        oh_delay = self._format_delay(closest)
        self._renderer.render_overhead(
            closest,
            progress=self._compute_flight_progress(closest),
            delay=oh_delay or "",
            delay_color=self._delay_color(oh_delay) if oh_delay else None,
        )

    def _display_stats(self, force_clear: bool = False) -> None:
        """Display flight statistics using the renderer's stat card layout.

        Uses all_aircraft_data (full ADS-B range) so stats reflect the true
        highest/fastest/closest across everything the receiver can see, not
        just the map_radius_miles subset.
        """
        if force_clear:
            self.display_manager.clear()

        # Use full-range data for stats; fall back to radius-filtered if empty
        stats_pool = self.all_aircraft_data or self.aircraft_data
        has_records = self.flight_records_enabled and (self._closest_record or self._farthest_record)

        if not stats_pool and not has_records:
            self._renderer.render_error("No Aircraft")
            return

        # When no live aircraft but records exist, jump straight to a record slot
        if not stats_pool and has_records:
            if self.current_stat < 3:
                self.current_stat = 3

        # Rotate stats every 10 seconds
        # Slots: 0=Closest, 1=Fastest, 2=Highest, 3=Record Closest, 4=Record Farthest
        current_time = time.time()
        num_stats = 3 + (2 if self.flight_records_enabled else 0)
        if current_time - self.last_stat_change >= self.stat_duration:
            self.current_stat = (self.current_stat + 1) % num_stats
            self.last_stat_change = current_time

        # Resolve which aircraft/record to show
        aircraft = None
        record_data = None
        title = ""
        title_color = (255, 255, 255)
        stat_label = ""
        stat_value = ""

        if self.current_stat == 0:
            aircraft = min(stats_pool.values(), key=lambda a: a['distance_miles'])
            title = "CLOSEST"
            title_color = (255, 100, 0)
            stat_label = "DST"
            stat_value = format_distance(aircraft['distance_miles'], self._renderer.units_legacy)
        elif self.current_stat == 1:
            aircraft = max(stats_pool.values(), key=lambda a: a['speed'])
            title = "FASTEST"
            title_color = (0, 255, 100)
            stat_label = "SPD"
            stat_value = self._renderer._fmt_spd(aircraft['speed'])
        elif self.current_stat == 2:
            aircraft = max(stats_pool.values(), key=lambda a: a['altitude'])
            title = "HIGHEST"
            title_color = (100, 150, 255)
            stat_label = "ALT"
            stat_value = self._renderer._fmt_alt(aircraft['altitude'])
        elif self.current_stat == 3 and self._closest_record:
            record_data = self._closest_record
            title = "REC CLOSE"
            title_color = (255, 80, 0)
            stat_label = "DST"
            stat_value = format_distance(record_data['distance_miles'], self._renderer.units_legacy)
        elif self.current_stat == 4 and self._farthest_record:
            record_data = self._farthest_record
            title = "REC FAR"
            title_color = (80, 150, 255)
            stat_label = "DST"
            stat_value = format_distance(record_data['distance_miles'], self._renderer.units_legacy)
        else:
            # Fallback to closest live
            if stats_pool:
                aircraft = min(stats_pool.values(), key=lambda a: a['distance_miles'])
                title = "CLOSEST"
                title_color = (255, 100, 0)
                stat_label = "DST"
                stat_value = format_distance(aircraft['distance_miles'], self._renderer.units_legacy)
            else:
                self._renderer.render_error("No Data")
                return

        # Build the data for the renderer
        if record_data:
            ac_data = record_data
            origin = record_data.get('origin', '')
            destination = record_data.get('destination', '')
            aircraft_type = record_data.get('aircraft_type', '')
            airline_icao = record_data.get('airline_icao', '')
            rec_ts = record_data.get('timestamp', '')
            if rec_ts:
                try:
                    rec_ts = datetime.fromisoformat(rec_ts).strftime('%m/%d %H:%M')
                except ValueError:
                    pass
            if not airline_icao:
                cs = record_data.get('callsign', '')
                if cs and len(cs) >= 4 and cs[:3].isalpha():
                    airline_icao = cs[:3].upper()
        else:
            ac_data = aircraft
            # Read only pre-enriched fields — no I/O during rendering
            origin = aircraft.get('origin', '')
            destination = aircraft.get('destination', '')
            aircraft_type = aircraft.get('aircraft_type', '')
            airline_icao = aircraft.get('airline_icao', '')

        self._renderer.render_stat_card(
            title=title,
            title_color=title_color,
            aircraft=ac_data,
            stat_label=stat_label,
            stat_value=stat_value,
            origin=origin,
            destination=destination,
            aircraft_type=aircraft_type,
            airline_icao=airline_icao,
            record_time=rec_ts if record_data else "",
        )

    def _build_metar_pages(self) -> list:
        """Assemble the ordered list of weather pages from the fetched data.

        Per configured airport: decoded METAR card, then (if enabled & present) a
        raw-METAR page, a TAF page, and a PIREP page; then a single trailing
        SIGMET/AIRMET advisories page. Each entry is a ``(kind, payload)`` tuple.
        """
        pages = []
        for icao in self.metar_airports:
            wx = self._metar_data.get(icao)
            if not wx:
                continue
            if wx.get('raw') or wx.get('flt_cat'):
                pages.append(('metar', wx))
            if self.metar_show_raw and wx.get('raw'):
                pages.append(('raw', {'icao': icao, 'raw': wx['raw']}))
            if self.metar_show_taf and wx.get('raw_taf'):
                pages.append(('taf', {'icao': icao, 'raw_taf': wx['raw_taf']}))
            if self.metar_show_pirep:
                pireps = self._pirep_data.get(icao) or []
                if pireps:
                    pages.append(('pirep', {'icao': icao, 'pireps': pireps}))
        if self.metar_show_sigmet and self._sigmet_data:
            pages.append(('sigmet', {'sigmets': self._sigmet_data}))
        return pages

    def _display_metar(self, force_clear: bool = False) -> None:
        """Display airport weather, rotating one page every ``metar_page_duration``
        seconds (same timed-rotation pattern as ``_display_stats``)."""
        if force_clear:
            self.display_manager.clear()

        pages = self._build_metar_pages()
        if not pages:
            self._renderer.render_error("NO WX")
            return

        current_time = time.time()
        if current_time - self._last_metar_page_change >= self.metar_page_duration:
            self._metar_page = (self._metar_page + 1) % len(pages)
            self._last_metar_page_change = current_time

        kind, payload = pages[self._metar_page % len(pages)]
        if kind == 'metar':
            self._renderer.render_metar_card(payload)
        elif kind == 'raw':
            self._renderer.render_metar_raw(payload['icao'], payload['raw'])
        elif kind == 'taf':
            self._renderer.render_taf_card(payload['icao'], payload['raw_taf'])
        elif kind == 'pirep':
            self._renderer.render_pirep_card(payload['icao'], payload['pireps'])
        elif kind == 'sigmet':
            self._renderer.render_sigmet_card(payload['sigmets'])

    def _get_available_modes(self) -> list:
        """Build the rotation slot list the framework cycles through.

        Backward compatible: when ``rotation_views`` is not configured the plugin
        exposes the single legacy ``flight_tracker`` slot and renders according to
        the ``display_mode`` setting (auto/map/stats/...) exactly as before.

        When ``rotation_views`` is configured, each selected view becomes its own
        rotation slot (``flight_tracker_<view>``). An empty list means the plugin
        contributes no scroll-through slots.

        The overhead live slot (``flight_tracker_live``) is appended whenever
        there is at least one other slot, even while live priority or the
        proximity alert is off. The core reads ``plugin.modes`` once, when the
        plugin is loaded or enabled, so a slot added later by
        ``on_config_change`` is never registered: turning live priority on in
        the web UI did nothing until a restart, because ``get_live_modes()``
        named a slot the core did not know. ``display()`` and
        ``_evaluate_proximity()`` return False for this slot unless both
        settings are on and a flight is locked, so the rotation skips it.

        With no views selected the live slot is added only while live priority
        is on, exactly as before. An empty ``plugin.modes`` makes the core fall
        back to the manifest's ``flight_tracker`` slot, which older configs
        saved with no view ticked rely on to keep the legacy screen; always
        listing the live slot there would replace that screen with one that is
        blank unless a plane is overhead. The cost is one edge: with no views
        selected, turning live priority on still needs a restart.
        """
        rotation_views = self.config.get('rotation_views', None)
        modes = []
        if rotation_views is None:
            modes.append('flight_tracker')
        else:
            for view in rotation_views:
                if view in self._VALID_ROTATION_VIEWS:
                    modes.append(f'flight_tracker_{view}')
        if modes or (self.proximity_enabled and self.live_priority_enabled):
            modes.append('flight_tracker_live')
        return modes

    def _closest_in_radius(self):
        """Return (icao, aircraft) for the closest aircraft within the alert radius,
        or (None, None) if nothing is within ``proximity_distance_miles``.

        Scans ``all_aircraft_data`` (the full fetched pool) rather than
        ``aircraft_data`` (the map_radius_miles subset) so the overhead/live-priority
        trigger is governed solely by ``proximity_distance_miles`` and is independent
        of the map view's ``map_radius_miles``. Otherwise a small map radius would
        silently cap the overhead radius at ``min(map_radius_miles, proximity_distance_miles)``."""
        pool = self.all_aircraft_data or self.aircraft_data
        if not pool:
            return None, None
        icao, ac = min(pool.items(), key=lambda kv: kv[1]['distance_miles'])
        if ac['distance_miles'] <= self.proximity_distance_miles:
            return icao, ac
        return None, None

    def _evaluate_proximity(self) -> bool:
        """Advance the overhead state machine and report whether a flight is live.

        IDLE -> LOCKED: when a plane enters the radius, lock onto that ICAO and show
            it for ``proximity_duration`` (the hard cap), refreshing its data each
            cycle so altitude/distance stay current — but never switching to a
            different (closer) plane mid-window.
        LOCKED -> COOLDOWN: once the cap elapses, release and suppress the preempt
            for ``proximity_cooldown`` so the normal rotation gets screen time.
        COOLDOWN -> IDLE: after the cooldown, the next plane in range can lock on.

        This is the single source of truth for the live state; it has side effects
        (acquiring/releasing the lock) and is safe to call repeatedly within a cycle.
        """
        if not (self.proximity_enabled and self.live_priority_enabled):
            return False
        now = time.time()

        if self._lock_icao is not None:
            # Keep the locked flight's data fresh while it is still tracked. Read
            # from the full pool so a flight outside map_radius_miles still refreshes.
            ac = self.all_aircraft_data.get(self._lock_icao) or self.aircraft_data.get(self._lock_icao)
            if ac is not None:
                self._lock_aircraft = ac
            # Hold for the full window even if the plane has left the radius, so a
            # plane that flew over still shows for the configured duration.
            if now - self._lock_start < self.proximity_duration:
                return True
            # Cap reached — release and start the cooldown.
            self._lock_icao = None
            self._cooldown_until = now + self.proximity_cooldown
            return False

        if now < self._cooldown_until:
            return False

        icao, ac = self._closest_in_radius()
        if icao is not None:
            self._lock_icao = icao
            self._lock_start = now
            self._lock_aircraft = ac
            return True
        return False

    def _view_has_content(self, view: str) -> bool:
        """Whether a scroll-through view has anything to render right now.

        Used to skip an enabled-but-empty rotation slot so the rotation moves on
        instead of dwelling on a blank/"No Aircraft" screen.
        """
        if view == 'stats':
            # Mirror _display_stats()'s "No Aircraft" guard: content exists when
            # there is live data in range or a saved record to show.
            stats_pool = self.all_aircraft_data or self.aircraft_data
            has_records = self.flight_records_enabled and (
                self._closest_record or self._farthest_record
            )
            return bool(stats_pool or has_records)
        if view == 'flight_tracking':
            return bool(self.tracked_flight_data)
        if view == 'metar':
            # Content exists once at least one configured airport has fetched weather.
            return bool(self.metar_enabled and self.metar_airports and self._metar_data)
        # map, area
        return bool(self.aircraft_data)

    def has_live_priority(self) -> bool:
        """Whether this plugin should preempt the rotation for overhead aircraft."""
        return bool(self.live_priority_enabled and self.proximity_enabled)

    def has_live_content(self) -> bool:
        """Live content = a flight is currently locked on (overhead) and not in cooldown."""
        return self._evaluate_proximity()

    def get_live_modes(self) -> list:
        """Return the live slot name when there is overhead content to preempt with."""
        if self.has_live_priority() and self.has_live_content():
            return ['flight_tracker_live']
        return []


    def validate_config(self) -> bool:
        """Validate plugin configuration."""
        if not super().validate_config():
            return False
        
        # Validate required configuration
        data_source = self.config.get('data_source', 'skyaware')
        if data_source == 'skyaware' and not self.config.get('skyaware_url'):
            self.logger.error("Missing required configuration: skyaware_url (required when data_source is 'skyaware')")
            return False
        
        # Validate location configuration
        center_lat = self.config.get('center_latitude')
        center_lon = self.config.get('center_longitude')
        if center_lat is None or center_lon is None:
            self.logger.error("Missing required configuration: center_latitude and center_longitude")
            return False
        
        if not (-90 <= center_lat <= 90):
            self.logger.error(f"Invalid center_latitude: {center_lat} (must be between -90 and 90)")
            return False
        
        if not (-180 <= center_lon <= 180):
            self.logger.error(f"Invalid center_longitude: {center_lon} (must be between -180 and 180)")
            return False
        
        # Validate map_radius_miles
        radius = self.config.get('map_radius_miles', 10)
        if not (1 <= radius <= 100):
            self.logger.error(f"Invalid map_radius_miles: {radius} (must be between 1 and 100)")
            return False
        
        # Validate update_interval
        interval = self.config.get('update_interval', 5)
        if not (1 <= interval <= 300):
            self.logger.error(f"Invalid update_interval: {interval} (must be between 1 and 300)")
            return False
        
        # Validate FlightAware API key if flight plans are enabled
        flight_plan_enabled = self._fa_config('enabled', False)
        api_key = self._fa_config('api_key', '')
        if flight_plan_enabled and not api_key:
            self.logger.warning(
                "Flight plans are enabled but no FlightAware API key is configured. "
                "Flight plan features will not work. "
                "Get a free API key at https://flightaware.com/aeroapi/ and add it to config_secrets.json"
            )
            # Don't fail validation - just warn, as the plugin can work without flight plans
        
        return True
