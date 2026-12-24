"""__PLUGIN_NAME__ -- __DESCRIPTION__

The starter shows the star count of a GitHub repository. Replace the fetch
(`_fetch`), the settings (`_load_config`) and the drawing (`display`) with your
own; keep the shape around them.

update() does all the network work and publishes one finished dict.
display() only draws that dict, and returns False when there is nothing to show.
"""

import re

from src.adaptive_layout import LADDER_ARCADE, LADDER_GRID, measure_ink
from src.common.api_helper import APIHelper
from src.plugin_system.base_plugin import BasePlugin

API_URL = "https://api.github.com/repos/{repo}"
REPO_PATTERN = re.compile(r"[\w.-]+/[\w.-]+")

RETRY_SECONDS = 60           # how soon to try again while there is no data
MAX_STALE_SECONDS = 86400    # after a failed fetch, show data up to this old

# Shipped look of each text element. These must match the defaults under
# customization.x-style-elements in config_schema.json.
STYLES = {
    "title_text": {"classic_font": "4x6-font.ttf", "classic_size": 6,
                   "classic_color": (150, 150, 150)},
    "value_text": {"classic_font": "PressStart2P-Regular.ttf", "classic_size": 8,
                   "classic_color": (255, 200, 0)},
    "detail_text": {"classic_font": "4x6-font.ttf", "classic_size": 6,
                    "classic_color": (0, 180, 255)},
}


class __CLASS_NAME__(BasePlugin):

    def __init__(self, plugin_id, config, display_manager, cache_manager, plugin_manager):
        super().__init__(plugin_id, config, display_manager, cache_manager, plugin_manager)
        self.api = APIHelper(default_timeout=10, max_retries=2, logger=self.logger)
        self.data = None  # replaced whole by update(), never edited in place
        self._load_config()

    # -- settings ----------------------------------------------------------

    def _load_config(self):
        """Read every setting here, so a save in the web UI applies them all."""
        self.repo = str(self.config.get("repo", "ChuckBuilds/LEDMatrix")).strip()
        self.update_interval = self.config.get("update_interval", 1800)

    def on_config_change(self, new_config):
        """The core calls this on save; it does not reload the plugin."""
        super().on_config_change(new_config)
        old_repo = self.repo
        self._load_config()
        if self.repo != old_repo:
            self.data = None  # belongs to the old setting

    def get_update_interval(self):
        # A hook rather than "update_interval" in manifest.json: the manifest
        # value would silently beat the user's setting.
        return RETRY_SECONDS if self.data is None else self.update_interval

    # -- data --------------------------------------------------------------

    def _cache_key(self):
        return f"{self.plugin_id}_{self.repo}"

    def update(self):
        key = self._cache_key()
        if self.data is None:
            # Restart or new setting: reuse a recent answer before fetching.
            self.data = self.cache_manager.get(key, max_age=self.update_interval)
            if self.data is not None:
                return

        fresh = self._fetch()
        if fresh is not None:
            # No ttl: an entry stored with one cannot be read as stale below.
            self.cache_manager.set(key, fresh)
            self.data = fresh
        else:
            self.data = self.cache_manager.get(key, max_age=MAX_STALE_SECONDS)

    def _fetch(self):
        """The fields display() needs, or None if the fetch failed."""
        if not REPO_PATTERN.fullmatch(self.repo):
            self.logger.warning("Repository must look like owner/name, got %r", self.repo)
            return None
        payload = self.api.get(API_URL.format(repo=self.repo))  # logs its own errors
        if not isinstance(payload, dict) or "stargazers_count" not in payload:
            return None
        return {
            "title": payload.get("name") or self.repo,
            "stars": int(payload["stargazers_count"]),
            "issues": int(payload.get("open_issues_count") or 0),
        }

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
        if width >= 6 * height:
            # A long strip: stacked rows would leave both ends empty.
            text, value = bounds.split_h(1, 1, gap=2)
            title, detail = text.split_v(1, 1)
        else:
            title, value, detail = bounds.split_v(1, 3, 1)
        self._draw_element("title_text", data["title"], title, LADDER_GRID)
        self._draw_element("value_text", f"{data['stars']:,}", value, LADDER_ARCADE)
        self._draw_element("detail_text", f"{data['issues']:,} open issues", detail, LADDER_GRID)

        self.display_manager.update_display()
        return True

    def _draw_element(self, element, text, region, ladder):
        """Draw text in a region: auto-sized, unless the user chose a font."""
        style = self.styles.style(element, **STYLES[element])
        if not style.visible:
            return
        region = region.offset(*style.offset)
        align = style.align or "center"
        if not style.user_forced:
            self.draw_fit(text, region, color=style.color, ladder=ladder, align=align)
            return
        text = self.layout.ellipsize(text, style.font, region.w)
        ink_width, ink_height, _, ink_top = measure_ink(text, style.font)
        x, y = region.align_xy(ink_width, ink_height, align)
        self.display_manager.draw_text(text, x=x, y=y - ink_top,
                                       color=style.color, font=style.font)
