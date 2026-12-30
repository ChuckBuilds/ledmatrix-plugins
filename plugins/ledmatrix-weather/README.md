-----------------------------------------------------------------------------------
### Connect with ChuckBuilds

- Show support on Youtube: https://www.youtube.com/@ChuckBuilds
- Stay in touch on Instagram: https://www.instagram.com/ChuckBuilds/
- Want to chat or need support? Reach out on the ChuckBuilds Discord: https://discord.com/invite/uW36dVAtcT
- Feeling Generous? Support the project:
  - Github Sponsorship: https://github.com/sponsors/ChuckBuilds
  - Buy Me a Coffee: https://buymeacoffee.com/chuckbuilds
  - Ko-fi: https://ko-fi.com/chuckbuilds/ 

-----------------------------------------------------------------------------------

# Weather Display Plugin

![Current conditions on a 128x32 panel: a cloud icon, "Partly Cloudy", the
temperature, the day's high and low, and UV, humidity, wind and feels-like
readings](../../docs/assets/ledmatrix-weather/hero.png)

*Every image in this README is real plugin output, rendered from a recorded
Open-Meteo response for Dallas on 2026-06-14 so it reproduces exactly.*

Comprehensive weather display plugin for LEDMatrix showing current conditions, hourly forecast, and daily forecast.

Current Weather:

<img width="768" height="192" alt="led_matrix_1765383629754" src="https://github.com/user-attachments/assets/346817dc-3ff1-4491-a5ad-e70747acf6d0" />

Hourly Forecast:

<img width="768" height="192" alt="led_matrix_1765383660051" src="https://github.com/user-attachments/assets/60533757-c22c-4654-a59c-6efa682eed3f" />

Daily Forecast:

<img width="768" height="192" alt="led_matrix_1765383688610" src="https://github.com/user-attachments/assets/6ed20a08-ebf0-482e-8ce9-60391fd064f3" />



## Features

- **Current conditions**: temperature, conditions icon, humidity, wind,
  feels-like, dew point, visibility, pressure (the extra ones need a wide enough panel)
- **Hourly forecast**: the next hours, up to 4
- **Daily forecast**: high/low for the next 3 days
- **Almanac**: sunrise/sunset, moon phase, day length
- **Precipitation radar**: animated RainViewer imagery over a real
  OpenStreetMap basemap (worldwide), with optional ~30 min of forecast
  (nowcast) frames and a retro WeatherStar vector-map style

## Requirements

- Internet connection
- No API key required — weather data comes from [Open-Meteo](https://open-meteo.com/),
  a free and open-source weather API
- Display size: 64x32 minimum; wider panels show more current conditions

## Configuration

### Configuration options

The plugin's full schema lives in
[`config_schema.json`](config_schema.json) — what you see in the web UI is
generated from it. The keys you'll touch most often:

| Key | Default | Notes |
|---|---|---|
| `enabled` | `false` | Master switch |
| `location_latitude` / `location_longitude` | `null` | Set both to skip geocoding and pin an exact position. Left null, the city, state and country below are geocoded once and cached. Advanced |
| `location_city` | `"Dallas"` | City name. Until you set it, the location from LEDMatrix's General tab is used |
| `location_state` | `"Texas"` | State/province, for your reference; the lookup matches city and country only. For a city name shared by two places, set latitude and longitude |
| `location_country` | `"US"` | ISO 3166-1 alpha-2 code |
| `units` | `"imperial"` | `"imperial"` (°F) or `"metric"` (°C) |
| `display_duration` | `30` | Seconds per mode (5–300) |
| `update_interval` | `1800` | Seconds between weather fetches (min 300) |
| `show_current_weather` | `true` | Toggle current conditions mode |
| `show_hourly_forecast` | `true` | Toggle hourly mode |
| `show_daily_forecast` | `true` | Toggle daily mode |
| `show_almanac` | `true` | Toggle almanac mode (sun/moon) |
| `show_radar` | `true` | Toggle precipitation radar mode |
| `show_alerts` | `true` | **Hidden (still declared); has no effect.** It only feeds live priority, which this plugin's settings do not offer, and no screen draws alerts |
| `show_feels_like` / `show_dew_point` / `show_visibility` / `show_pressure` | `true` | Extra current-conditions metrics, in the bottom bar. Dew point, visibility and pressure are dropped, in that order, when the panel is too narrow |
| `radar_map_style` | `"osm"` | Basemap: `osm`, `carto`, `carto_dark`, `esri` (real tiles, worldwide) or `vector` (retro WeatherStar state outlines, US-only). Tile styles fall back to the vector map automatically when tiles can't be fetched |
| `radar_range_miles` | `75` | Distance from your location to the panel edge (10–500). Replaces the deprecated `radar_zoom`. While this is left at `75`, an old config's `radar_zoom` other than `6` still sets the range (4=200, 5=100, 7=25, 8=12 miles); set any other range to override it |
| `radar_show_nowcast` | `true` | Append ~30 min of predicted radar (`FCST +10m` … with yellow dots) after the observed frames |
| `radar_tile_server` | `"https://maps.chuck-builds.com"` | Self-hosted OSM tile server for the `osm` style (`{server}/tile/{z}/{x}/{y}.png`); public mirrors are the fallback |
| `radar_map_brightness` | `0.5` | Dim the tile basemap so precipitation pops on the matrix |
| `radar_line_color` | `[0, 130, 70]` | RGB for state outlines (vector style / fallback) |
| `radar_fill_color` | `[15, 25, 15]` | RGB for land fill (`[0,0,0]` = outlines only) |
| `radar_update_interval` | `180` | Seconds between new-frame checks (60–1800). Checks are cheap; tiles only download when RainViewer publishes a new frame |
| `radar_past_frames` | `6` | Observed frames to animate (~10 min apart) |
| `radar_frame_seconds` / `radar_loop_pause_seconds` | `0.5` / `1.5` | Animation pacing: per-frame time and the hold on the newest frame |
| `radar_in_vegas` | `true` | In the Vegas ticker, show the animated radar after the forecast cards (needs LEDMatrix core 3.8.0 and `show_radar` on). Off leaves the radar out of the ticker; the full-screen radar mode is unaffected |
| `dynamic_duration.enabled` | `false` | Opt-in: hold the radar until a full animation loop completes rather than cutting mid-loop |
| `dynamic_duration.max_duration_seconds` | `60` | Ceiling on that hold, in seconds (10–300), so a slow loop cannot monopolise the panel |
| `customization` | *(shipped styling)* | Font, size, colour, visibility and position offsets for the current-conditions screen's elements: `condition_text`, `temp_text`, `high_low_text`, `metric_text` (bottom bar) and `weather_icon`. Edited from the **Display Customization** section of the web UI. Needs a core with the element-style system; older cores ignore it |

## Display modes

The plugin registers these modes in `manifest.json` and the display
controller rotates through them in order:

| Mode | Description |
|---|---|
| `weather` | Current conditions: temperature, icon, humidity, wind, plus optional feels-like / dew point / visibility / pressure on wider displays |
| `hourly_forecast` | The next hours, up to 4 |
| `daily_forecast` | High/low for the next 3 days |
| `almanac` | Sunrise, sunset, moon phase, day length |
| `radar` | Animated precipitation radar (RainViewer) over an OSM or vector basemap, with optional nowcast frames |

![The five display modes](../../docs/assets/ledmatrix-weather/modes.png)

The radar panel above is rendered with no network access, so it shows the
overlay — the location crosshair and the frame timestamp — over an empty
basemap. On a connected display the basemap tiles and the precipitation frames
fill it; those come from live tile servers, which is why this one screen cannot
be reproduced from a recording the way the others are.

Every mode adapts to the panel. The current-conditions screen fits as many of
the bottom-bar readings as the panel's width allows, dropping dew point,
visibility and pressure first:

![Current conditions on four panel sizes](../../docs/assets/ledmatrix-weather/panel-sizes.png)

Weather alerts are fetched from the
[NWS API](https://www.weather.gov/documentation/services-web-api) (US
locations only), but no screen draws them yet, and `show_alerts` is hidden
because it has no effect from the settings page.

## Usage

The plugin auto-rotates through enabled display modes based on
`display_duration`. Toggle individual modes on or off with the
`show_*` keys above (or the matching toggles in the web UI).

## Data sources

| Data | Source | Key required |
|---|---|---|
| Current conditions, forecast, almanac | [Open-Meteo](https://open-meteo.com/) | None |
| Weather alerts | [NWS API](https://www.weather.gov/documentation/services-web-api) (US only) | None |
| Precipitation radar | [RainViewer](https://www.rainviewer.com/api.html) | None |
| Radar basemap tiles | Self-hosted/[OpenStreetMap](https://www.openstreetmap.org) (or Carto/Esri per `radar_map_style`) | None |

## Troubleshooting

**No weather data displayed / "No Data" on screen:**
- Verify internet connection
- Ensure location is spelled correctly (`location_city` must be a city
  name that Open-Meteo's geocoding can resolve)
- Check plugin logs for specific error messages

**Slow updates:**
- Lower `update_interval` for fresher data (minimum 300 s); the default
  1800 s (30 min) is recommended since weather rarely changes faster

**Radar not showing:**
- Radar uses RainViewer and updates on a separate `radar_update_interval`
  (default 180 s); allow a minute for the first tiles to load — frames are
  fetched in the background across update cycles

**Radar map is the green-outline vector style instead of a real map:**
- That's the automatic fallback when basemap tiles can't be fetched. Check
  connectivity to your `radar_tile_server` (or leave it empty to use public
  OSM mirrors), and note the `vector` style is the only offline-friendly one

## License

GPL-3.0 License - see main LEDMatrix repository for details.
