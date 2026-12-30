# Recipes

Additions to the template. Each works on core 3.8.0 unless it says otherwise.

- [Several screens](#several-screens)
- [Scrolling](#scrolling)
- [Animation](#animation)
- [Images and logos](#images-and-logos)
- [API keys](#api-keys)
- [Time and time zones](#time-and-time-zones)
- [Dates](#dates)
- [Taking over the screen](#taking-over-the-screen)
- [Vegas mode](#vegas-mode)
- [More Python files](#more-python-files)
- [Settings form](#settings-form)

## Several screens

List each one in the manifest's `display_modes`. Names are global, so prefix them
with the plugin id: `["surf_waves", "surf_tide"]`. Then accept the mode:

```python
def display(self, force_clear=False, display_mode=None):
    if display_mode == "surf_tide":
        return self._draw_tide(force_clear)
    return self._draw_waves(force_clear)
```

The core passes `display_mode` only when the signature has it. Return `False` for
a screen with no data and the rotation skips just that one.

## Scrolling

Use the core's `ScrollHelper` with `scroll_config`. Do not move text with your own
counter or `time.sleep()`: `update_display()` already waits for the panel.

```python
from PIL import Image, ImageDraw
from src.common import scroll_config
from src.common.scroll_helper import ScrollHelper

needs_high_fps = True   # class attribute; without it display() runs once a second

def __init__(self, ...):
    ...
    self.scroll = ScrollHelper(self.display_manager.width,
                               self.display_manager.height, self.logger)
    self._load_config()

def _load_config(self):
    ...
    self.scroll_settings = scroll_config.configure(
        self.scroll, plugin_config=self.config, global_config=self.global_config,
        display_manager=self.display_manager, plugin_logger=self.logger)

def display(self, force_clear=False):
    data = self.data
    if data is None:
        return False
    if force_clear or self.scroll.cached_image is None:
        self.scroll.set_scrolling_image(self._build_strip(data))
        self.scroll.reset_scroll()
    self.display_manager.set_scrolling_state(True, frame_hold=self.scroll_settings.frame_hold)
    self.scroll.update_scroll_position()
    self.display_manager.image = self.scroll.get_visible_portion()
    self.display_manager.update_display()
    if self.scroll.is_scroll_complete():
        self.display_manager.set_scrolling_state(False)
    return True

def supports_dynamic_duration(self):
    return True

def is_cycle_complete(self):
    return self.scroll.is_scroll_complete()   # stay until the text has gone by

def reset_cycle_state(self):
    self.scroll.reset_scroll()
```

- Leaving out `frame_hold` makes slow speeds run too fast.
- Build the strip once per turn, not per frame. It is an ordinary PIL image as
  tall as the panel. On your own `ImageDraw`, set `draw.fontmode = "1"`: LED
  text must not be anti-aliased.
- Settings: `scroll_speed` (pixels per frame) and `scroll_delay` (seconds per
  frame), both `x-advanced`. The core reads them for you.
- When only one line is too long, consider shortening or stacking it first.
  Static text is easier to read.

## Animation

`display()` runs once a second by default, so anything faster looks random. Set
`needs_high_fps = True` on the class (or a property, read as each turn starts)
to be called about 125 times a second. Work out positions from
`time.monotonic()`, not from a count of calls, and draw a complete picture on
every call. Leave it off for a screen that does not move: it costs CPU.

## Images and logos

```python
self.draw_image(logo, region, crop_to_ink=True, cache_key=f"logo:{name}")
```

- Load or download in `update()` and keep the PIL image in memory.
- Always pass a stable `cache_key`, or resizing repeats.
- For pixel art add `resample=RESAMPLE_NEAREST` from `src.adaptive_images`.
- There is no `display_manager.draw_image()`. To place pixels yourself, use
  `self.display_manager.image.paste(img, (x, y), img)` with an RGBA image.
- Ship only images the project may redistribute.

## API keys

```json
"api_key": {
  "type": "string", "default": "", "x-secret": true,
  "title": "API key", "description": "Free key from example.com/developers"
}
```

Read it with `self.config.get("api_key", "")`; the core merges the secret in. With
no key, log one clear warning and leave `self.data` as `None`. Prefer a header to
a query string, because `APIHelper` logs the URL of a failed request.

## Time and time zones

`datetime.now()` is the Pi's zone, often UTC. Use the one set in LEDMatrix:

```python
from zoneinfo import ZoneInfo

now = datetime.now(ZoneInfo(self.global_config.get("timezone") or "UTC"))
```

A bad name raises, so catch it and fall back. Compute countdowns in `display()`
from a stored end time, so they tick between updates. For steady previews, set
`"freeze_time": "2026-08-01 15:25:00"` in `test/harness.json`.

## Dates

```json
"trip_date": {
  "type": "string", "default": "", "x-widget": "date-picker",
  "title": "Date", "description": "Nothing is shown until you set it"
}
```

It is stored as `YYYY-MM-DD`. Parse it in `_load_config()` with
`date.fromisoformat()`, catch `ValueError`, and return `False` from `display()` while
it is empty or past. Compare with today in the user's time zone, as above.

## Taking over the screen

**While something is live**, such as a game or a running print: override
`has_live_content()` to return `True` during it, and add a `live_priority` boolean
to the schema (default `false`), which the core reads. Return a shorter
`get_update_interval()` during that time. Values below 5 seconds are raised to 5.

**For one event**, such as a doorbell:

```python
request = getattr(self, "request_on_demand", None)   # core 3.8.1 and newer
if request:
    request(mode="my_alert", duration=15)
```

It is safe from any thread. `end_on_demand()` gives the screen back. If the
plugin depends on it, raise the version floor instead of guarding it.

Stop threads and close connections in `cleanup()`, and call `super().cleanup()`.

## Vegas mode

Vegas mode joins all plugins into one moving strip. The manifest's
`vegas_participation` says how a plugin takes part: `scroll` (its screen moves
past), `pause` (the strip stops for it) or `exclude`. With `scroll`, the core
captures `display()`. For a list of items, return one image each from
`get_vegas_content()`. Check it with `render_plugin.py --vegas`.

## More Python files

Import helpers at the top of `manager.py`, by plain name, and prefix the file name
with the plugin: `surf_api.py`, not `api.py`. Relative imports do not work, and an
import inside a function can pick up another plugin's file of the same name.

List new packages in `requirements.txt` with a minimum version. Prefer ones that
install on a Raspberry Pi without compiling.

## Settings form

- Keep the main form short; mark fine tuning `"x-advanced": true`.
- Fixed choices: `enum`, with `"x-options": {"labels": {"value": "Label"}}`.
- Colors: a three-integer array with `"x-widget": "color-picker"`. For the color
  of a text element, use `x-style-elements` as the template does.
- Never rename or drop a setting after release; people's saved values use the name.
