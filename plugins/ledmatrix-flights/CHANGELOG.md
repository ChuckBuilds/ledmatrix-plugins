# Changelog

## [1.16.4] - 2026-12-04

### Fixed
- Offline database settings work: `offline_database_auto_update` and
  `offline_database_update_interval_days` were stored but never passed to the
  aircraft database, which always re-downloaded on a fixed 30-day schedule.
  The interval now sets the age that triggers a download, and auto-update off
  keeps the current copy (a missing or empty database is still downloaded).
  Both settings are visible again.

## [1.16.3] - 2026-12-04

### Changed
- Settings tooltips corrected to match what each setting does; settings that
  have no effect are hidden from the web UI (saved configs still load). No
  behavior change.

## [1.16.2] - 2026-11-20
### Fixed
- FR24 detail lookups (the clickhandler endpoint: airline name, airports,
  timing) back off when FlightRadar24 answers 429. A refused lookup was
  dropped and re-queued on the next pass, so it was asked again every
  cycle, three at a time, each refusal logging a warning. Lookups now go
  out at most one a second, pause for a doubling interval after a 429 (or
  for Retry-After) with one warning per pause, and stay queued while paused.
- Retry-After is now a minimum wait for every public feed's throttle, not the
  whole wait: FR24 answers 429 with `Retry-After: 0`, which alone meant no
  pause at all.

## [1.16.0] - 2026-09-30

### Added
- Gliding map in Vegas mode (LEDMatrix 3.8.0 live Vegas elements): while the
  flight map scrolls through the ticker, aircraft move smoothly between
  position reports. Each is dead-reckoned along its track at its ground speed
  from its own position time (up to 20 s); a small disagreement at the next
  report eases out over 1.5 s, a large one (over 6 px) or a new aircraft
  snaps, and an aircraft that stops reporting holds where it was drawn.
  Trails end at the drawn aircraft. The map is redrawn without the plugin's
  lock from the published snapshot and the background the last full render
  used, so no tile or network work happens per frame. `map_glide` (default
  on) and `map_glide_hz` (default 4, 1-10; the ticker caps it at its
  `live_max_hz`, and at 1 Hz without the GIL-releasing rgbmatrix binding).
- A partial map background (tiles still missing) is kept for 10 s instead of
  being recomposed on every render, and replaced as soon as a missing tile
  arrives.

### Changed
- While the plugin is in the Vegas ticker it counts as visible, so FR24
  enrichment and flight-plan lookups keep running there; weather (METAR) still
  runs only when the plugin is on screen in normal rotation.
- Requires LEDMatrix core 3.8.0 (`ledmatrix_min_version` and
  `compatible_versions`), the first release with live Vegas elements. The
  store refuses to install or update this version onto an older core.

## [1.15.0] - 2026-09-30

### Changed
- Every aircraft carries `pos_age` (seconds, from the data source's own clock
  at send time: SkyAware and adsb.fi/adsb.lol `seen_pos`, else `seen`, plus the
  payload's age; OpenSky `time_position`, else `last_contact`, against its
  `Date` header; FlightRadar24's position timestamp), `track_valid` and
  `pos_stale`. Nothing draws them yet; a gliding Vegas map will.
- The map is drawn from an immutable `MapSnapshot` that `update()` publishes
  as soon as the aircraft are in, ahead of the enrichment and detail fetches,
  and again even when a later step raises: a slow or failing network step no
  longer holds back or freezes the map. The renderer never reads the live
  aircraft dicts. `_render_map_image` is `_map_layer` plus `_draw_heads`, and
  draws exactly what it drew before.
- The map projection is worked out once per snapshot and size, and the two
  per-point debug messages are formatted only with debug logging on.
- `get_vegas_content_type()` follows the same auto-mode order as
  `get_vegas_content()`: an aircraft overhead that also matches the anchor
  airport is reported as the single static card that is shown.

## [1.14.7] - 2026-09-28

### Changed
- Removed code that nothing called. No change in behaviour.

## [1.14.6] - 2026-09-28

### Fixed
- The FlightAware budget recovers on its own: the mid-month cap and the 95%
  monthly stop no longer stick past the month (they were written into
  daily_api_budget until a restart), the month's call count resets on the 1st,
  and cached flight plans are shown even when the day's budget is spent.

## [1.14.5] - 2026-09-28

### Fixed
- Five settings now do what they say. aircraft_categories no longer hides
  every aircraft on the adsb.fi/adsb.lol sources: their fetcher now keeps the
  API's category field. anchor_airport matches routes in either code system:
  FR24 enrichment supplies IATA and the adsbnet route lookup ICAO, so an
  anchor entered one way never matched the other. trail_length 0 draws no
  trail instead of an unlimited one. Tiles are cached per tile source, so
  changing or clearing custom_tile_server no longer serves the old server's
  tiles for up to a year; tiles from the default server keep their existing
  cache names. show_aircraft_icon now controls the logo on area-mode cards.

## [1.14.4] - 2026-09-28

### Changed
- Hides config controls that nothing reads: the deprecated flat FlightAware
  keys (the nested FlightAware section always wins), the flat
  background_service, show_banner (nothing draws a banner), scroll_speed (no
  view scrolls), and opensky_username/password (only the opensky source reads
  them, and no setting offers it). units and max_aircraft now say what they
  do. No behaviour change: hidden keys stay declared, so saved configs still
  load.

## [1.14.3] - 2026-09-27

### Fixed
- **Two in-memory caches no longer grow for as long as the plugin runs.** The
  cache that rate-limits the off-screen-coordinate debug line gained a key for
  every new off-screen position and never dropped one; expired keys are now
  pruned at most once per 30 s, and the line is logged exactly as before. The
  FR24 flight-detail cache kept every flight's full response forever; entries
  past their 12-hour TTL are now evicted, with a cap of 500.

## [1.14.1] - 2026-09-16

### Fixed
- **Paid FlightAware calls follow `flightaware.enabled`.** The enrichment
  factory built the paid AeroAPI provider whenever `enrichment_provider` was
  `flightaware` and a key was saved, so switching "Enable paid FlightAware API
  calls" off kept every tracked-flight route lookup billing. It now also needs
  `flightaware.enabled`, and falls back to the free adsb.lol lookup otherwise.
- **A key saved as `flightaware_api_key` works again.** Start-up copied every
  nested `flightaware.*` value over its flat key, and the core merges the
  section's defaults into every config, so the empty `flightaware.api_key`
  replaced a key saved under the old flat name, which the README's
  `config_secrets.json` example used. The flat key is now used when the
  section's key is blank.

### Changed
- **`flight_plan_enabled` is not read.** It has been overridden by the section's
  default since the section was added. Honouring it now would restart paid calls
  on boards whose settings page shows FlightAware off, so paid calls need
  `flightaware.enabled`. The other flat FlightAware keys are not read either; a
  flat value that differs from its default and from the section logs a warning
  naming it.
- **`live_update_interval` defaults to 5**, not 2. The core runs a plugin's
  `update()` at most every 5 seconds, so a 2-second live fetch never happened.
  Values below 5 act as 5 for both intervals, and the descriptions say so.

## [1.14.0] - 2026-09-15

### Changed
- **`flight_tracker_live` is registered whenever the plugin has another slot.**
  The core reads a plugin's display modes once, when the plugin loads.
  `flight_tracker_live` was listed only while live priority was already on, so
  a board started with it off never registered the slot; enabling it from the
  web UI rebuilt `self.modes`, but the core's live scan ignores slots it has not
  registered and nothing preempted until the display restarted. The slot is now
  registered next to the legacy `flight_tracker` slot or the selected rotation
  views, and skipped while live priority is off or nothing is overhead, so
  turning live priority on takes effect without a restart.
- **Expected log line.** While the live slot is skipped the core logs
  `Plugin ledmatrix-flights display() returned False for mode flight_tracker_live`
  at INFO once per rotation. It is harmless.
- **No views selected: unchanged.** With `rotation_views: []` the live slot is
  still listed only while live priority is on. The core falls back to the
  manifest's `flight_tracker` slot when a plugin lists no modes, and configs
  saved with no view ticked rely on that to keep the legacy screen. The
  remaining edge: on such a board, turning live priority on needs a restart.

### Fixed
- **Code defaults match `config_schema.json`.** `tile_provider`,
  `fade_intensity`, `custom_tile_server`, `show_trails`, `header_color`,
  `show_aircraft_icon` and `max_api_calls_per_hour` fell back to different
  values in code than the schema declares. That only mattered when a key was
  missing from the saved config, where the board then disagreed with the web UI.

### Removed
- **`max_ledmatrix_version` from the manifest.** The core never reads it, and a
  core that started honouring `"3.0.0"` would lock the plugin out. Added a
  manifest `category` so the registry can sync it.

## [1.13.4] - 2026-09-12

### Removed
- **`convert_to_plugin.py`.** A one-off migration script that opened
  `flight_manager_original.py` at import time, with no `__main__` guard, and
  that file exists nowhere -- so any tool that imported or collected it failed
  with `FileNotFoundError`. Nothing referenced it; plugin behaviour is unchanged.

## [1.13.3] - 2026-09-11

### Fixed
- **Small text is drawn on the font's pixel grid again.** `4x6-font` and
  `PressStart2P` are pixel faces: they rasterise cleanly only at whole multiples
  of their design grid (7 and 8 respectively). Off the grid FreeType
  anti-aliases to fake the in-between stroke widths — and on an LED panel that
  is a dim lamp, not a soft edge. Worse, these plugins draw 1-bit
  (`fontmode = "1"`), and the mono rasteriser thresholds each glyph at 50%
  coverage: at ppem 6 every 4x6 glyph came out 3px wide instead of 4, so `W`/`M`
  and `0`/`8` lost the pixels that distinguish them.

  The off-grid sizes also made rendering host-dependent. At ppem 6 `getlength`
  returns a fractional advance whose value depends on the installed FreeType
  (4.28px under Pillow 12.3, 5.0px under 11.3), so two boards on the same
  config measured the same string up to 17%% apart and centred it differently.
  On-grid sizes agree across both builds.

  Every rung of the font ladder is now on its face's grid. Between 5px and 12px
  the whole palette has only two crisp sizes — 4x6 at 7 and PressStart2P at 8 —
  so the small and medium rungs now coincide. That is not a lost hierarchy: of
  the old 6/8/10 and 8/10/12 ladders only the 8s were ever crisp, so the tiers
  differed by blur as much as by size. On 64-tall panels the large rungs move up
  to PressStart2P 16 and 4x6 14. A finer re-tier needs layout work, not just a
  font size.

## [1.13.2] - 2026-09-09

### Fixed
- **An unreachable receiver no longer costs a connect timeout on every poll.** When `adsb-feeder.local` (or whatever `skyaware_url` points at) goes away, `_fetch_aircraft_data()` used to pay the full 5-second timeout on every single poll and log an ERROR each time — on a measured rig that was 22 of the last 24 hours' worth of errors. Failures now back off from 30 seconds, doubling to a five-minute ceiling, and drop to DEBUG once the wait stops growing, so an extended outage costs a handful of lines instead of one per poll forever. Recovery logs once at INFO. This is the same shape `_TILE_FAILURE_COOLDOWN` already uses for map tiles.
  The cost was never confined to this plugin: the core runs every plugin's `update()` on a single shared worker, so a dead host here delayed every other plugin's refresh behind it.

### Changed
- **Per-poll tracing moved to DEBUG.** `Fetching aircraft data from …`, `Received data, processing aircraft…` and `Currently tracking N aircraft` fired on every poll — the existing `is_visible` INFO/DEBUG split never narrowed anything, because a plugin in rotation is visible nearly all the time. `display(): mode=…` now logs at INFO only when the mode actually changes (627 lines an hour on the measured rig). Together these were roughly 1,100 journal lines an hour. The `Summary - …` line is untouched: it is already throttled on state change with a five-minute heartbeat.

## [1.12.7] - 2026-08-03

### Fixed
- **Map background cache could hand a render the wrong size**: the cached
  composite is already cropped to the display aspect ratio and resized to the
  panel, but it was keyed on centre and zoom alone. Vegas narrows the display
  manager while requesting content, so the rotation and the ticker ask for the
  same view at different widths — and whichever rendered second was served the
  other one's image. `_render_map_image()` copies that background, so the whole
  frame came back at the wrong size, with aircraft and trails projected for the
  size it didn't get. The cache now keys on the display size as well, holding
  one entry per size and dropping them all when the centre or zoom moves, so
  neither path re-tiles when they alternate.

## [1.12.6] - 2026-07-29

### Fixed
- **Vegas scroll map was missing trails, the centre marker and the aircraft
  count**: `get_vegas_content()` reimplemented a cut-down version of the map
  view that drew only the background and the aircraft dots, so aircraft trails
  never appeared in the ticker even with `show_trails` enabled — and neither did
  the white centre-position dot or the aircraft count. Both paths now share a
  single `_render_map_image()`, so the ticker renders the same map as the normal
  rotation and cannot drift from it again.

