# LEDMatrix plugin guide for AI assistants

This one file is everything an assistant needs to write a plugin for
[LEDMatrix](https://github.com/ChuckBuilds/LEDMatrix), the software that shows
sports, weather, clocks and more on an RGB LED panel.

**If you want a plugin:** paste this whole file into ChatGPT, Claude, Gemini or
another assistant, then add a line like:

> Make a plugin that shows how many days are left until my holiday, on a 128x32 panel.

You don't need to know Python. [Part 9](#9-put-it-on-the-display) says how to get
the result onto your display. If you use a coding assistant that can run commands,
open it in a clone of this repository instead: it finds its own instructions there
and can test the plugin before you do.

Everything below is written to the assistant.

## 1. How to work

1. Settle these first. Ask only what the request leaves open.
   - What is on screen, and what is the one thing to read from across a room?
   - Where does the data come from? Prefer sources without a key. If you are not
     sure of an address or its response, say so instead of inventing one, and ask
     the person to open it in a browser and paste what they see.
   - What should be changeable in the settings?
   - The panel size in pixels, and the author name to show (it is public).
2. Write every file **in full**, one code block per file, with its path above it.
   Never answer with "the rest stays the same".
3. Use only the methods in [part 5](#5-what-you-can-call). If something is not
   listed, say you are unsure.
4. Say that you have not run it, unless you have. Then give the steps of part 9.

## 2. What a plugin is

A folder. LEDMatrix imports the class in it, calls `update()` now and then to get
data, and `display()` to draw it.

```text
trip-countdown/          the folder name is the plugin's id
  manifest.json          name, version, class
  config_schema.json     the settings; the web page builds its form from this
  manager.py             the code
  requirements.txt       only if it needs a Python package LEDMatrix lacks
  README.md              what it does and its settings
```

- The id uses lowercase letters, digits and single hyphens. The folder name and
  the manifest's `id` must be the same.
- `class_name` in the manifest must be the class in `manager.py`.
- `display_modes` lists the plugin's screens. Names are shared by all plugins, so
  start them with the plugin's id, with underscores: `trip_countdown`.
- `requests` and `Pillow` are already installed. Don't list them.

## 3. Example without internet: a countdown

`trip-countdown/manifest.json`

```json
{
  "id": "trip-countdown",
  "name": "Trip Countdown",
  "version": "1.0.0",
  "author": "Your Name",
  "description": "Days left until your trip",
  "entry_point": "manager.py",
  "class_name": "TripCountdownPlugin",
  "category": "custom",
  "tags": ["countdown"],
  "display_modes": ["trip_countdown"],
  "config_schema": "config_schema.json",
  "compatible_versions": [">=3.8.0"],
  "versions": [
    {
      "version": "1.0.0",
      "released": "2026-12-30",
      "ledmatrix_min_version": "3.8.0",
      "notes": "First release."
    }
  ],
  "last_updated": "2026-12-30"
}
```

`trip-countdown/config_schema.json`

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "title": "Trip Countdown",
  "x-propertyOrder": ["enabled", "label", "trip_date", "number_color", "display_duration"],
  "properties": {
    "enabled": {
      "type": "boolean",
      "default": false,
      "title": "Enabled",
      "description": "Show this plugin in the rotation"
    },
    "label": {
      "type": "string",
      "default": "Holiday",
      "maxLength": 40,
      "title": "Label",
      "description": "Text above the number"
    },
    "trip_date": {
      "type": "string",
      "default": "",
      "x-widget": "date-picker",
      "title": "Date",
      "description": "The day you leave. Nothing is shown until you set it, or after it has passed"
    },
    "number_color": {
      "type": "array",
      "items": {"type": "integer", "minimum": 0, "maximum": 255},
      "minItems": 3,
      "maxItems": 3,
      "default": [255, 200, 0],
      "x-widget": "color-picker",
      "title": "Number color",
      "description": "Color of the number"
    },
    "display_duration": {
      "type": "number",
      "default": 15,
      "minimum": 1,
      "maximum": 300,
      "title": "Display Duration",
      "description": "Seconds to show this screen each time it comes round"
    }
  }
}
```

`trip-countdown/manager.py`

```python
"""Trip Countdown -- days left until your trip."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from src.adaptive_layout import LADDER_ARCADE, FontStep
from src.plugin_system.base_plugin import BasePlugin

# Bigger steps first, so the number also fills a tall panel.
BIG_NUMBERS = (FontStep("press_start", 64), FontStep("press_start", 48)) + LADDER_ARCADE


class TripCountdownPlugin(BasePlugin):

    def __init__(self, plugin_id, config, display_manager, cache_manager, plugin_manager):
        super().__init__(plugin_id, config, display_manager, cache_manager, plugin_manager)
        self._load_config()

    def _load_config(self):
        """Read every setting here, so a save on the web page applies them all."""
        self.label = str(self.config.get("label", "Holiday")).strip()
        self.color = tuple(self.config.get("number_color", [255, 200, 0]))
        self.trip_date = None
        text = str(self.config.get("trip_date", "") or "").strip()
        if text:
            try:
                self.trip_date = date.fromisoformat(text)
            except ValueError:
                self.logger.warning("The date must look like 2027-07-15, got %r", text)

    def on_config_change(self, new_config):
        super().on_config_change(new_config)
        self._load_config()

    def _today(self):
        # The time zone set in LEDMatrix; the device's own clock is often UTC.
        try:
            return datetime.now(ZoneInfo(self.global_config.get("timezone") or "UTC")).date()
        except (KeyError, ValueError, OSError):
            return datetime.now().date()

    def update(self):
        pass  # nothing to fetch

    def display(self, force_clear=False):
        days = (self.trip_date - self._today()).days if self.trip_date else -1
        if days < 0:
            return False  # nothing to show: the rotation moves on

        if force_clear:
            self.display_manager.clear()
        width, height = self.display_manager.width, self.display_manager.height
        # Erase the last picture. clear() blanks the panel itself and can flicker.
        self.display_manager.draw.rectangle((0, 0, width - 1, height - 1), fill=(0, 0, 0))

        area = self.layout.bounds.inset(1)
        if width >= 6 * height:
            top, middle = area.split_h(1, 1, gap=2)      # a long strip: side by side
        else:
            top, middle = area.split_v(1, 2, gap=1)      # otherwise: stacked
        self.draw_fit(self.label, top, color=(150, 150, 150))
        self.draw_fit(f"{days}d" if days else "today", middle,
                      color=self.color, ladder=BIG_NUMBERS)

        self.display_manager.update_display()
        return True
```

## 4. Example with internet: the temperature outside

The manifest is like the one above, with its own `id`, `name`, `description`,
`class_name` and `display_modes`.

`outside-temperature/config_schema.json`

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "title": "Outside Temperature",
  "x-propertyOrder": ["enabled", "latitude", "longitude", "unit", "display_duration", "update_interval"],
  "properties": {
    "enabled": {
      "type": "boolean",
      "default": false,
      "title": "Enabled",
      "description": "Show this plugin in the rotation"
    },
    "latitude": {
      "type": "number",
      "default": 40.71,
      "minimum": -90,
      "maximum": 90,
      "title": "Latitude",
      "description": "North is positive, for example 40.71"
    },
    "longitude": {
      "type": "number",
      "default": -74.01,
      "minimum": -180,
      "maximum": 180,
      "title": "Longitude",
      "description": "East is positive, for example -74.01"
    },
    "unit": {
      "type": "string",
      "enum": ["fahrenheit", "celsius"],
      "default": "fahrenheit",
      "x-options": {"labels": {"fahrenheit": "°F", "celsius": "°C"}},
      "title": "Unit",
      "description": "Temperature unit"
    },
    "display_duration": {
      "type": "number",
      "default": 15,
      "minimum": 1,
      "maximum": 300,
      "title": "Display Duration",
      "description": "Seconds to show this screen each time it comes round"
    },
    "update_interval": {
      "type": "integer",
      "default": 900,
      "minimum": 300,
      "maximum": 86400,
      "title": "Update Interval",
      "description": "Seconds between updates",
      "x-advanced": true
    }
  }
}
```

`outside-temperature/manager.py`

```python
"""Outside Temperature -- the temperature now, from open-meteo.com (no key)."""

from src.adaptive_layout import LADDER_ARCADE, FontStep
from src.common.api_helper import APIHelper
from src.plugin_system.base_plugin import BasePlugin

API_URL = "https://api.open-meteo.com/v1/forecast"
RETRY_SECONDS = 60          # how soon to try again while there is no data
MAX_STALE_SECONDS = 7200    # after a failed fetch, show data up to this old
BIG_NUMBERS = (FontStep("press_start", 64), FontStep("press_start", 48)) + LADDER_ARCADE


class OutsideTemperaturePlugin(BasePlugin):

    def __init__(self, plugin_id, config, display_manager, cache_manager, plugin_manager):
        super().__init__(plugin_id, config, display_manager, cache_manager, plugin_manager)
        self.api = APIHelper(default_timeout=10, max_retries=2, logger=self.logger)
        self.data = None  # update() replaces it whole; display() only reads it
        self._load_config()

    def _load_config(self):
        self.latitude = self.config.get("latitude", 40.71)
        self.longitude = self.config.get("longitude", -74.01)
        self.unit = self.config.get("unit", "fahrenheit")
        self.update_interval = self.config.get("update_interval", 900)

    def on_config_change(self, new_config):
        super().on_config_change(new_config)
        old_key = self._cache_key()
        self._load_config()
        if self._cache_key() != old_key:
            self.data = None  # belongs to the old place or unit

    def get_update_interval(self):
        return RETRY_SECONDS if self.data is None else self.update_interval

    def _cache_key(self):
        # Start with the plugin id; include every setting that changes the answer.
        return f"{self.plugin_id}_{self.latitude}_{self.longitude}_{self.unit}"

    def update(self):
        key = self._cache_key()
        if self.data is None:
            # After a restart, reuse a recent answer instead of asking again.
            self.data = self.cache_manager.get(key, max_age=self.update_interval)
            if self.data is not None:
                return
        fresh = self._fetch()
        if fresh is not None:
            self.cache_manager.set(key, fresh)
            self.data = fresh
        else:
            self.data = self.cache_manager.get(key, max_age=MAX_STALE_SECONDS)

    def _fetch(self):
        """What display() needs, or None if the request failed."""
        answer = self.api.get(API_URL, params={
            "latitude": self.latitude, "longitude": self.longitude,
            "current": "temperature_2m", "temperature_unit": self.unit})
        try:
            return {"degrees": round(float(answer["current"]["temperature_2m"]))}
        except (KeyError, TypeError, ValueError):
            return None

    def display(self, force_clear=False):
        data = self.data
        if data is None:
            return False
        if force_clear:
            self.display_manager.clear()
        width, height = self.display_manager.width, self.display_manager.height
        self.display_manager.draw.rectangle((0, 0, width - 1, height - 1), fill=(0, 0, 0))

        area = self.layout.bounds.inset(1)
        if width >= 6 * height:
            top, middle = area.split_h(1, 1, gap=2)
        else:
            top, middle = area.split_v(1, 2, gap=1)
        letter = "F" if self.unit == "fahrenheit" else "C"
        self.draw_fit("Outside now", top, color=(150, 150, 150))
        self.draw_fit(f"{data['degrees']}{letter}", middle, color=(0, 180, 255), ladder=BIG_NUMBERS)

        self.display_manager.update_display()
        return True
```

## 5. What you can call

All of it works on LEDMatrix 3.8.0 and newer, unless noted.

**You write these** in your class:

| Method | When LEDMatrix calls it |
|---|---|
| `__init__(self, plugin_id, config, display_manager, cache_manager, plugin_manager)` | Once. Call `super().__init__(...)` first. Keep these names |
| `update(self)` | From time to time. The only place for network requests |
| `display(self, force_clear=False)` | About once a second while your screen is up. Return `True` after drawing, `False` when there is nothing to show |
| `on_config_change(self, new_config)` | When settings are saved; the plugin is not restarted. Call `super()` first |
| `get_update_interval(self)` | Optional. Seconds until the next `update()` |
| `has_live_content(self)` | Optional. `True` while something urgent is on; needs a `live_priority` setting (boolean, default `false`) |
| `cleanup(self)` | Optional. Stop threads, close connections, then `super().cleanup()` |

**You can use these** on `self`:

| Member | What it does |
|---|---|
| `config` | The settings, with secrets merged in: `self.config.get("label", "Holiday")` |
| `global_config` | LEDMatrix's own settings, such as `timezone` |
| `logger` | `self.logger.info("...")`, `warning`, `error` |
| `draw_fit(text, region, color=(255, 255, 255), ladder=None, align="center", valign="center")` | Draws text in the largest font that fits; shortens it with "…" if none does. `align`: `left`, `center`, `right`; `valign`: `top`, `center`, `bottom` |
| `draw_image(img, region, mode="contain", crop_to_ink=False, cache_key=None)` | Fits a PIL image into a region. Always pass a fixed `cache_key` |
| `layout.bounds` | The whole panel as a region |
| `request_on_demand(mode=..., duration=...)` | Takes the screen now, for a doorbell or timer. Core 3.8.1 |

**Regions** are rectangles with `x`, `y`, `w`, `h`. Each method returns new ones:
`inset(1)`, `split_v(1, 2, gap=1)` (rows, by weight), `split_h(1, 1, gap=2)`
(columns), `top_band(8)`, `bottom_band(8)`, `left_col(32)`, `right_col(32)`,
`offset(dx, dy)`.

**Font ladders** from `src.adaptive_layout`: `LADDER_GRID` (the default, for words)
and `LADDER_ARCADE` (chunky, for numbers).

**`self.display_manager`:**

| Member | What it does |
|---|---|
| `width`, `height` | Panel size in pixels |
| `draw` | PIL `ImageDraw` for lines, rectangles and circles |
| `image` | The PIL picture. Paste with `image.paste(img, (x, y), img)` |
| `clear()` | Blanks the panel. Only when `force_clear` is true |
| `update_display()` | Shows what you drew. Call it once, at the end |

**`self.cache_manager`:** `get(key, max_age=seconds)` returns the value or `None`;
`set(key, value)` stores something JSON can hold.

**`APIHelper`** from `src.common.api_helper`: `get(url, params=None, headers=None)`
returns the decoded JSON, or `None` on any failure. It retries and logs errors by
itself.

## 6. Settings

Each entry under `properties` becomes a field in the form. Give each one a
`title`, a `description`, a `default` and limits, and list its name in
`x-propertyOrder`: a name missing there is not shown.

| Setting | JSON |
|---|---|
| Text | `{"type": "string", "default": "", "maxLength": 40}` |
| Whole number | `{"type": "integer", "default": 5, "minimum": 1, "maximum": 10}` |
| On/off | `{"type": "boolean", "default": true}` |
| Choice | `{"type": "string", "enum": ["a", "b"], "default": "a", "x-options": {"labels": {"a": "First", "b": "Second"}}}` |
| Color | As `number_color` in part 3 |
| Date (`2027-07-15`) | `{"type": "string", "default": "", "x-widget": "date-picker"}` |
| Time (`18:30`) | `{"type": "string", "default": "18:30", "x-widget": "time-picker"}` |
| Key or password | `{"type": "string", "default": "", "x-secret": true}` |
| List of texts | `{"type": "array", "items": {"type": "string"}, "default": []}` |

Add `"x-advanced": true` to a setting most people never change. Other names for
`x-widget` that work: `slider`, `radio-group`, `timezone-selector`, `textarea`,
`day-selector`, `checkbox-group`. Don't make up others: they are ignored.

## 7. Rules

1. Network requests only in `update()`. In `display()` they freeze the panel.
2. Return `False` from `display()` when there is nothing to show. Otherwise a black
   panel stays up for the whole turn.
3. Read settings in `_load_config()`, called from both `__init__` and
   `on_config_change()`.
4. Place everything with regions, never fixed coordinates. Panels run from 64x32 to
   256x128 and larger.
5. Few words, large. People read this from across a room.
6. Don't put `update_interval` in the manifest: it silently beats the setting.
7. Expect missing fields, empty lists and very long names in any data.
8. Replace `self.data` in one step. Never change it in place.
9. Mark keys `"x-secret": true`, and never write a real one into a file. Without a
   key, log one clear warning and show nothing.
10. Read the source's terms: some forbid this use or limit requests.

**These do not exist or do not work:** `display_manager.draw_image()`,
`time.sleep()` for animation, imports like `from .helper import x`, `x-sensitive`,
your own `while True` loop.

## 8. More than one still screen

**Several screens.** List each in `display_modes` and accept the name:

```python
def display(self, force_clear=False, display_mode=None):
    if display_mode == "surf_report_tide":
        return self._draw_tide(force_clear)
    return self._draw_waves(force_clear)
```

**Animation.** Put `needs_high_fps = True` in the class and `display()` runs up to
125 times a second. Work out positions from `time.monotonic()`, and draw a complete
picture every time. Leave it off otherwise: it costs processor time.

**Scrolling.** First try shorter or stacked text, which is easier to read. If it
must scroll, use the core's helper as shown in the
[scrolling recipe](https://github.com/ChuckBuilds/ledmatrix-plugins/blob/main/.claude/skills/ledmatrix-plugin/references/recipes.md#scrolling).
If you can't open that page, ask the person to paste it. Don't write your own.

**A second Python file.** Name it after the plugin (`surf_report_api.py`) and import
it at the top of `manager.py`: `from surf_report_api import fetch_tides`.

## 9. Put it on the display

Tell the person this. A plugin is a program with full access to the device it runs
on, including saved keys, so they should only install code they trust.

**Through GitHub, all in the browser**

1. Create a free account and a new **public** repository, for example
   `ledmatrix-trip-countdown`.
2. **Add file > Upload files**, and upload the plugin's files. `manifest.json` must
   be at the top level, not inside a folder.
3. On the LEDMatrix web page (`http://<address>:5000`), open **Plugin Manager**, find
   **Install from GitHub**, paste the repository's address and install.
4. Turn the plugin on, open its own tab, fill in the settings and save.

**By copying the folder**, for people who use SSH: run
`scp -r trip-countdown <user>@<address>:~/LEDMatrix/plugin-repos/`, then press
**Restart Display Service** on the **Overview** tab.

**For a new version**, raise `version` in `manifest.json` and add a matching entry at
the top of `versions`.

## 10. When it doesn't work

Ask for the messages on the **Logs** tab that name the plugin, what the panel shows
(a photo helps), and the settings used, **without keys**.

| What they see | Look at |
|---|---|
| The plugin is not in the list | Folder name and `id` differ, or a JSON file has a mistake |
| It is on but never appears | `display()` returned `False`: no data, no key, or a date in the past |
| `Class ... not found` | `class_name` differs from the class in `manager.py` |
| A setting is missing from the form | It is not in `x-propertyOrder` |
| Saved settings change nothing | It is read outside `_load_config()` |
| Text ends in "…" | Shorter words, or a larger region for it |

To share a working plugin with everyone, see
[SUBMISSION.md](https://github.com/ChuckBuilds/ledmatrix-plugins/blob/main/SUBMISSION.md).
