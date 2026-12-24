"""Latest Earthquake -- the most recent big earthquake anywhere in the world.

update() does all the network work and publishes one finished dict.
display() only draws that dict, and returns False when there is nothing to show.

Data: U.S. Geological Survey (USGS), no key needed.
"""

import re
import time
import unicodedata
from datetime import datetime, timezone

from PIL import Image

from src.adaptive_layout import LADDER_ARCADE, LADDER_GRID, measure_ink
from src.common.api_helper import APIHelper
from src.plugin_system.base_plugin import BasePlugin

# USGS asks displays to poll its feeds. The search is only for what the feed
# cannot answer: the last big earthquake when the past week had none.
FEED_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson"
SEARCH_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
FEED_SECONDS = 7 * 86400
SEARCH_START = "1970-01-01"

RETRY_SECONDS = 60           # how soon to try again while there is no data
MAX_STALE_SECONDS = 86400    # after a failed fetch, show data up to this old

# "55 km SSE of Town, Country": group 1 is "SSE of Town, Country"
DISTANCE = re.compile(r"^\d+(?:\.\d+)?\s*km\s+([NSEW]{1,3} of .+)$")
# Famous ones are renamed: "2025 Kamchatka Peninsula, Russia Earthquake"
NAMED = re.compile(r"^(?:\d{4}\s+)?(.+?)(?:\s+Earthquake)?$", re.IGNORECASE)
DIRECTION = re.compile(r"^[NSEW]{1,3} of ")

# Shipped look of each text element. These must match the defaults under
# customization.x-style-elements in config_schema.json.
STYLES = {
    "magnitude_text": {"classic_font": "PressStart2P-Regular.ttf", "classic_size": 16,
                       "classic_color": (255, 90, 0)},
    "label_text": {"classic_font": "4x6-font.ttf", "classic_size": 6,
                   "classic_color": (170, 170, 170)},
    "place_text": {"classic_font": "4x6-font.ttf", "classic_size": 6,
                   "classic_color": (255, 255, 255)},
    "near_text": {"classic_font": "4x6-font.ttf", "classic_size": 6,
                  "classic_color": (0, 190, 255)},
    "age_text": {"classic_font": "4x6-font.ttf", "classic_size": 6,
                 "classic_color": (255, 210, 0)},
}


def split_place(raw):
    """USGS place text as (country or region, spot within it or "")."""
    # The panel fonts lack many accented letters: "Ōfunato" becomes "Ofunato".
    text = unicodedata.normalize("NFKD", str(raw or ""))
    text = " ".join(text.encode("ascii", "ignore").decode().split())
    distance = DISTANCE.match(text)
    if distance:
        text = distance.group(1)
    elif text:
        text = NAMED.match(text).group(1)
    near, _, region = text.rpartition(",")
    near, region = near.strip(" ,"), region.strip()
    if not near or not region:
        text = text.strip(" ,") or "Unknown place"
        return text[0].upper() + text[1:], ""
    if region == "CA":
        region = "California"
    # Shorter words mean larger letters: "East of" matches USGS's own "E of", and
    # "South Georgia and the South Sandwich Islands" fits no panel in full.
    near = re.sub(r"^(north|south|east|west) of ", lambda m: m[1][0].upper() + " of ",
                  near, flags=re.IGNORECASE)
    region = region.split(" and the ")[0]
    return region, near[0].upper() + near[1:]


def describe_age(then, now):
    """How long ago, or the date once a count of days would be hard to read."""
    seconds = max(0, now - then)
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    for size, unit, limit in ((3600, "hour", 86400), (86400, "day", 60 * 86400)):
        if seconds < limit:
            count = int(seconds // size)
            return f"{count} {unit} ago" if count == 1 else f"{count} {unit}s ago"
    day = datetime.fromtimestamp(then, timezone.utc)
    return f"{day.day} {day:%b %Y}"


def wrap_two(text):
    """Split at the space that leaves the two lines closest in length."""
    spaces = [i for i, char in enumerate(text) if char == " "]
    if not spaces:
        return [text]
    middle = min(spaces, key=lambda i: abs(len(text) - 1 - 2 * i))
    return [text[:middle], text[middle + 1:]]


class LatestEarthquakePlugin(BasePlugin):

    def __init__(self, plugin_id, config, display_manager, cache_manager, plugin_manager):
        super().__init__(plugin_id, config, display_manager, cache_manager, plugin_manager)
        self.api = APIHelper(default_timeout=10, max_retries=2, logger=self.logger)
        self.data = None  # replaced whole by update(), never edited in place
        self._load_config()

    # -- settings ----------------------------------------------------------

    def _load_config(self):
        """Read every setting here, so a save in the web UI applies them all."""
        self.min_magnitude = float(self.config.get("min_magnitude", 6.0))
        self.update_interval = self.config.get("update_interval", 300)

    def on_config_change(self, new_config):
        """The core calls this on save; it does not reload the plugin."""
        super().on_config_change(new_config)
        old_minimum = self.min_magnitude
        self._load_config()
        if self.min_magnitude != old_minimum:
            self.data = None  # belongs to the old setting

    def get_update_interval(self):
        # A hook rather than "update_interval" in manifest.json: the manifest
        # value would silently beat the user's setting.
        return RETRY_SECONDS if self.data is None else self.update_interval

    # -- data --------------------------------------------------------------

    def _cache_key(self):
        return f"{self.plugin_id}_{self.min_magnitude:.1f}"

    def update(self):
        key = self._cache_key()
        if self.data is None:
            # Restart or new setting: reuse a recent answer before fetching.
            self.data = self.cache_manager.get(key, max_age=self.update_interval)
            if self.data is not None:
                return

        fresh = self._fetch(self.data)
        if fresh is not None:
            # No ttl: an entry stored with one cannot be read as stale below.
            self.cache_manager.set(key, fresh)
        else:
            fresh = self.cache_manager.get(key, max_age=MAX_STALE_SECONDS)
        if key == self._cache_key():  # else the setting changed while fetching
            self.data = fresh

    def _fetch(self, known):
        """The latest big earthquake, or None if the fetch failed."""
        feed = self.api.get(FEED_URL)  # logs its own errors
        if not isinstance(feed, dict) or not isinstance(feed.get("features"), list):
            return None
        latest = self._newest(feed["features"])
        if latest is not None:
            return latest
        # None this week. The one on screen still stands if it is older than the
        # feed; a newer one missing from the feed was withdrawn or downgraded.
        if known is not None and known["time"] < time.time() - FEED_SECONDS:
            return known
        found = self.api.get(SEARCH_URL, params={
            "format": "geojson", "eventtype": "earthquake", "orderby": "time",
            "limit": 1, "minmagnitude": self.min_magnitude, "starttime": SEARCH_START})
        if not isinstance(found, dict):
            return None
        return self._newest(found.get("features") or [])

    def _newest(self, features):
        quakes = []
        for feature in features:
            info = feature.get("properties") or {}
            magnitude, when = info.get("mag"), info.get("time")
            if magnitude is None or when is None or info.get("type") != "earthquake":
                continue
            if magnitude >= self.min_magnitude:
                quakes.append((when, magnitude, info.get("place")))
        if not quakes:
            return None
        when, magnitude, place = max(quakes, key=lambda quake: quake[0])
        region, near = split_place(place)
        return {"magnitude": float(magnitude), "region": region, "near": near,
                "time": when / 1000}  # USGS sends milliseconds

    # -- drawing -----------------------------------------------------------

    def display(self, force_clear=False):
        data = self.data
        if data is None:
            return False  # the rotation moves on instead of showing a blank panel

        if force_clear:
            self.display_manager.clear()
        width, height = self.display_manager.width, self.display_manager.height
        # Erase the last frame on the canvas. clear() blanks the panel itself,
        # so calling it every frame can flicker.
        self.display_manager.draw.rectangle((0, 0, width - 1, height - 1), fill=(0, 0, 0))

        bounds = self.layout.bounds.inset(1)
        number = f"{data['magnitude']:.1f}"
        if width >= 2.5 * height:
            # Wide panel: big number on the left, words on the right.
            align = "left"
            if width >= 6 * height:
                left = bounds.left_col(int(height * 3.2))
                self._draw_element("magnitude_text", f"M{number}", left, LADDER_ARCADE)
            else:
                left = bounds.left_col(int(height * 1.5))
                value, label = left.split_v(3, 1, gap=1)
                self._draw_element("magnitude_text", number, value, LADDER_ARCADE)
                self._draw_element("label_text", "MAGNITUDE", label, LADDER_GRID)
            words = bounds.right_col(bounds.w - left.w - self.layout.px(4))
            top, middle, bottom = words.split_v(1, 1, 1)
        else:
            align = "center"
            if height < 48:
                value, top, bottom = bounds.split_v(4, 3, 3)
                middle = None  # no room for the nearest town
            else:
                value, top, middle, bottom = bounds.split_v(4, 2, 2, 2, gap=1)
            self._draw_element("magnitude_text", f"M{number}", value, LADDER_ARCADE)

        self._draw_place(data, top, middle, align)
        self._draw_element("age_text", describe_age(data["time"], time.time()), bottom,
                           LADDER_GRID, align)

        self.display_manager.update_display()
        return True

    def get_vegas_content(self):
        """The scrolling-ticker card: the number, then the words right beside it.

        display() spreads across the panel, which leaves a gap in the ticker.
        Each part gets a canvas of its own, so neither is squeezed for width.
        """
        data = self.data
        if data is None:
            return None

        def draw_number(bounds):
            value, label = bounds.split_v(3, 1, gap=1)
            self._draw_element("magnitude_text", f"{data['magnitude']:.1f}", value, LADDER_ARCADE)
            self._draw_element("label_text", "MAGNITUDE", label, LADDER_GRID)

        def draw_words(bounds):
            top, middle, bottom = bounds.split_v(1, 1, 1)
            self._draw_place(data, top, middle, "left")
            self._draw_element("age_text", describe_age(data["time"], time.time()), bottom,
                               LADDER_GRID, "left")

        parts = []
        for draw in (draw_number, draw_words):
            with self.display_manager.offscreen() as surface:
                draw(self.layout.bounds.inset(1))
                ink = surface.image.getbbox()
                if ink:
                    parts.append(surface.image.crop((ink[0], 0, ink[2], surface.image.height)))
        if not parts:
            return None  # every element is hidden
        gap = max(4, parts[0].height // 6)
        card = Image.new("RGB", (sum(part.width for part in parts) + gap * (len(parts) - 1),
                                 parts[0].height))
        x = 0
        for part in parts:
            card.paste(part, (x, 0))
            x += part.width + gap
        return card

    def _draw_place(self, data, top, middle, align):
        region, near = data["region"], data["near"]
        if middle is None:
            self._draw_element("place_text", region, top, LADDER_GRID, align)
        elif near:
            self._draw_element("place_text", region, top, LADDER_GRID, align)
            self._draw_element("near_text", self._shorten(near, middle), middle,
                               LADDER_GRID, align)
        else:
            # "Southern East Pacific Rise": one name over both lines.
            for line, row in zip(wrap_two(region), (top, middle)):
                self._draw_element("place_text", line, row, LADDER_GRID, align)

    def _shorten(self, near, box):
        """Drop "SSE of ", then the second half of a double name, before cutting."""
        town = DIRECTION.sub("", near)
        for text in (near, town, town.split("-")[0]):
            if self.layout.fit_text(text, box, LADDER_GRID, ellipsis=False).fits:
                return text
        return town

    def _draw_element(self, element, text, region, ladder, align="center"):
        """Draw text in a region: auto-sized, unless the user chose a font."""
        style = self.styles.style(element, **STYLES[element])
        if not style.visible:
            return
        region = region.offset(*style.offset)
        align = style.align or align
        if not style.user_forced:
            self.draw_fit(text, region, color=style.color, ladder=ladder, align=align)
            return
        text = self.layout.ellipsize(text, style.font, region.w)
        ink_width, ink_height, _, ink_top = measure_ink(text, style.font)
        x, y = region.align_xy(ink_width, ink_height, align)
        self.display_manager.draw_text(text, x=x, y=y - ink_top,
                                       color=style.color, font=style.font)
