---
name: ledmatrix-plugin
description: Create, change, check or publish a plugin for LEDMatrix, the Raspberry Pi RGB LED matrix display (ChuckBuilds/LEDMatrix). Use when someone wants to show something new on their LED matrix or panel, has an idea for a LEDMatrix plugin, or is working on a plugin's manager.py, manifest.json or config_schema.json.
---

# LEDMatrix plugins

A plugin is a folder the LEDMatrix core loads: a Python class with `update()`
(get data) and `display()` (draw it), a manifest, and a settings schema the web
UI turns into a form. Start from the template in this skill. It already follows
the project's conventions and passes its checks.

Many people making a plugin are new to Python. Explain choices in plain words,
and do the setup for them where you can.

## 1. Agree on the plugin

Settle these before writing code. Ask only what the request leaves open.

- What is on screen, and what is the one thing to read from across a room?
- Where does the data come from? Find the real endpoint, fetch it once and look
  at the response. Check whether it needs a key, its rate limit, and its terms.
- What should people be able to change in the web UI?
- Which panel size do they have?
- What author name should it carry? It is public in the store, so do not take it
  from their account or computer. If you cannot ask, use `Unknown` and say so.

If a plugin in the [store](https://github.com/ChuckBuilds/ledmatrix-plugins#available-plugins)
already does this, say so. Improving it may suit them better.

## 2. Set up

You need a LEDMatrix core checkout, 3.8.0 or newer, and a Python that has its
requirements. No Pi or panel is needed.

```bash
git clone https://github.com/ChuckBuilds/LEDMatrix.git
cd LEDMatrix
python3 -m venv .venv      # Python 3.11 to 3.13; with uv: uv venv --seed -p 3.13 .venv
.venv/bin/pip install -r requirements.txt -r requirements-emulator.txt -r requirements-test.txt
```

On Windows the interpreter is `.venv\Scripts\python`. Below, `PY` is that
interpreter, `CORE` the core checkout, and `SKILL` this skill's folder. Write the
full paths out in commands; shell variables can trigger extra permission prompts.

## 3. Create it

```bash
PY SKILL/scripts/new_plugin.py surf-report --name "Surf Report" \
  --author "Their Name" --description "Wave height and tide for your beach" --dest PARENT
```

`PARENT` is `plugins/` in a `ledmatrix-plugins` checkout if they want it in the
official repository, or any folder if it will have its own repository.

The result runs as it is: it shows a GitHub repository's stars. Run the check in
step 5 once now, so a later failure is known to come from your change.

## 4. Make it theirs

Work through the files together. A setting or field usually touches all of them.

| File | Change |
|---|---|
| `manager.py` | `_load_config`, `_cache_key`, `_fetch`, `display`, `STYLES` |
| `config_schema.json` | One property per setting, also listed in `x-propertyOrder` |
| `test/fixtures/mock.json` | What `_fetch` returns, under the key `_cache_key` builds |
| `test/harness.json` | `config` values that lead to that cache key |
| `test_*.py` | Keep each behaviour tested; change the sample data |
| `README.md`, `manifest.json` | Settings table, tags, category |

Remove what the plugin does not use. One that fetches nothing, such as a clock or a
countdown, needs none of these; `update()` stays, with only `pass` in it:

- `manager.py`: `APIHelper`, `self.data`, `_cache_key`, `_fetch`,
  `get_update_interval` and the constants at the top that only they use
- `config_schema.json`: `update_interval`, also in `x-propertyOrder`
- `test/fixtures/` and the `mock_data` line in `test/harness.json`
- the tests about fetching, failed fetches and the cache

Read [references/recipes.md](references/recipes.md) before adding scrolling,
animation, several screens, images, API keys, time zones, alerts that take over
the screen, or extra Python files. Each has a trap that looks fine in a preview
and fails on a panel.

### Rules

These come from bugs that shipped.

1. **Network calls go in `update()`, never `display()`.** `display()` runs on the
   render loop, so a slow request freezes the panel.
2. **Return `False` from `display()` when there is nothing to show**, and `True`
   after drawing. Anything else holds a blank panel for the whole turn.
3. **Read settings in `_load_config()`**, which `on_config_change()` also calls.
   Saving in the web UI does not restart the plugin.
4. **Lay out from `self.layout`**, never fixed coordinates. Panels run from 64x32
   to 256x128 and beyond. Text should grow on a big panel, not just fit.
5. **Do not put `update_interval` in the manifest** if it is a setting. The
   manifest value silently wins. Use `get_update_interval()`.
6. **Do not call `clear()` on every frame.** It blanks the panel and can flicker.
   Draw a black rectangle over the canvas, as the template does.
7. **Give every setting a `default`, a `description` and limits**, and use the same
   default in `config.get()`. A property missing from `x-propertyOrder` never
   appears in the form.
8. **Publish data in one assignment** (`self.data = new`), and never edit it in place.
9. **Mark keys and passwords `"x-secret": true`.** Never commit or log a real one.
10. **Use `self.logger`**, and do not log on every frame.

## 5. Check it, and look at it

```bash
PY SKILL/scripts/check.py PARENT/surf-report --core CORE
cd PARENT/surf-report && PYTHONPATH=CORE PY -m pytest -q
```

`check.py` renders every screen at eight panel sizes, fails on a crash, on
drawing past the edge or on a mostly empty panel, and prints the path of a
contact sheet. **Open that image every time.** The check cannot see cramped,
ugly or cut-off text. Look for:

- text shortened with "…", or touching the edge or its neighbour
- small content in the middle of a large panel. "fill: extent" in the output says how
  much of the width and height is used. For taller numbers put bigger steps first:
  `(FontStep("press_start", 64), FontStep("press_start", 48)) + LADDER_ARCADE`
- dim colors, thin detail, or more words than anyone can read in a few seconds

Try awkward data too: the longest name, a huge number, zero, a missing field.
The fixture hides the network, so also run the real thing once:

```bash
cd CORE && PY scripts/render_plugin.py --plugin surf-report --plugin-dir PARENT --output FILE.png
```

`render_plugin.py` ignores the fixture and fetches for real. Pass settings with
`--config '{"key": "value"}'`. A black picture means `display()` drew nothing, usually
because a setting is empty or the fetch failed. To let the person
play with the settings, run `PY scripts/dev_server.py` in `CORE` after linking
the plugin with `scripts/dev/dev_plugin_setup.sh link surf-report PATH`, then
open http://localhost:5001.

Say which of these you ran. A preview is not a panel: say so if it has not been
tried on real hardware.

## 6. Share it

Read [references/publishing.md](references/publishing.md) when they want it on
their Pi, in the store, or updated after a release. Ask before you push, open a
pull request or change anything on their Pi.

## Looking things up

Do not guess at a core method. Read it in the checkout:

| For | Read |
|---|---|
| Any method a plugin can call or override | `CORE/docs/PLUGIN_API_REFERENCE.md`, `CORE/src/plugin_system/base_plugin.py` |
| Regions, text fitting, images | `CORE/docs/ADAPTIVE_LAYOUT.md` |
| Fonts, colors and offsets people can change | `CORE/docs/PLUGIN_ELEMENT_STYLING.md` |
| Form widgets | `CORE/web_interface/static/v3/js/widgets/README.md` |
| Conventions and CI | [plugin guide](https://github.com/ChuckBuilds/ledmatrix-plugins/tree/main/docs/plugin-development) |

Existing plugins are good for ideas, but many predate these helpers. Where an
older plugin and this skill differ, follow this skill. Start a sports scoreboard
from an existing scoreboard plugin instead; they share code in the core.
