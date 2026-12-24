# Changelog

## [1.43.7] - 2026-12-22

### Fixed
- The Betting Odds x/y offsets (Customization > Layout) now move the odds on
  the full-screen scorebug. Only the scroll cards read them before. The
  default position is unchanged.

## [1.43.6] - 2026-12-20

### Fixed
- A team with no logo file no longer replaces its scroll/Vegas card with one
  line of text ("AWAY@HOME" or "Logo Error"): the card draws as usual, score
  and clock included, with the team's abbreviation where its logo would be
  (ChuckBuilds/LEDMatrix#808). A logo LEDMatrix does not ship is now fetched
  in the background as soon as the game is read, as football-scoreboard
  does, so a board that only scrolls gets it too; teams ESPN has no logo for
  get core's placeholder (ChuckBuilds/LEDMatrix#809).

## [1.43.5] - 2026-12-04

### Fixed
- `background_service.enabled` works: off fetches the season schedule on the
  plugin's own thread. The managers ignored it and always used the background
  service. The setting is visible again.

## [1.43.4] - 2026-12-04

### Changed
- Settings tooltips corrected to match what each setting does; settings that
  have no effect are hidden from the web UI (saved configs still load). No
  behavior change.

## [1.43.3] - 2026-12-03

### Changed
- `recent_games_to_show` / `upcoming_games_to_show` help text now matches what the setting does: a count per favorite with the
  favorites-only toggle on, a total shared across favorites (plus other games)
  with it off, and a league-wide total with no favorites. No behavior change.

## [1.43.1] - 2026-11-03

### Changed
- Requires LEDMatrix core 3.9.0 (`ledmatrix_min_version` and
  `compatible_versions`), the first release whose display controller blanks
  the panel once when every mode is empty. This version no longer blanks the
  panel itself, so on an older core the last card would stay up. The store
  refuses to install or update this version onto an older core.

### Fixed
- Switching screens no longer flashes the panel black. `display_manager.clear()`
  writes black straight to the matrix, and every card was drawn after a clear
  whenever `force_clear` was set: on a mode change, a block boundary, or a gap
  of over 5 s between `display()` calls (a slow `update()` holding the plugin
  lock). Rendering the card took long enough for the black to show, so a board
  with one favourite team flashed and came back on the same card. Each card is
  now drawn into a new frame that replaces the old one whole: the panel keeps
  the previous frame until the new one is ready, and an unchanged card is not
  pushed at all.
- A mode with nothing to show no longer blanks the panel on its way past. It
  returns False and the controller moves on, and blanks the panel itself once
  when every mode is empty. The recent screen blanked on every frame while its
  list was empty, even without `force_clear`.

## [1.43.0] - 2026-10-19

### Changed
- Requires LEDMatrix core 3.8.7 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_view_model.py`. The store refuses to install or update
  this version onto an older core.
- Uses core's game view model: `SportsCore` inherits
  `SportsViewModelMixin` (`src.common.sports_view_model`).

### Removed
- This plugin's copies of core's game view model on `SportsCore`:
  `_extract_game_details_common`, `_status_is_final`, `_score_text`,
  `_team_logo_url`, `_extract_team_record`, the default `_logo_filename`
  and the `_CALLED_OFF_STATUS_NAMES` / `_NOT_PLAYED_STATUS_NAMES` sets.

No change in behaviour.

## [1.42.0] - 2026-10-13

### Changed
- One rule decides whether a game is final in every scoreboard: state "post",
  not marked uncompleted, and not postponed, canceled, suspended, abandoned,
  delayed or a pending forfeit or no-contest. A forfeit is a result.
- A finished game whose feed omits ESPN's `completed` flag is final (judged on
  its state and status); it used to stay off Recent.
- A game ESPN files as delayed after it ended is no longer shown as a result;
  it reads "Delayed" until ESPN calls it final.
- Halftime reads "HALF" without a clock after it (it read "HALF 0:00").
- A team's logo URL is its `logo` first, then the first of its `logos` (the
  other way round before).
- The game's unread `broadcast` metadata is always text.
- NRL keeps a logo per team id through the `_logo_filename` seam
  (`BaseNrlManager`); unchanged.
- `_extract_game_details_common`, which builds the game every screen draws, is
  now one body in all nine scoreboards, with its helpers `_status_is_final`,
  `_score_text`, `_team_logo_url`, `_extract_team_record` and the
  `_logo_filename` seam beside it.

### Fixed
- A game ESPN reports as suspended, canceled or abandoned while still "in
  progress" leaves the live screen.
- Team records also come from the team-schedule shape
  (`record[0].displayValue`), so a record that feed carries is shown.
- A competitor without its own `id` takes its team's, so the game is still
  shown (it was dropped).

## [1.41.0] - 2026-10-13

### Changed
- Requires LEDMatrix core 3.8.6 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_live_fetch.py`. The store refuses to install or update
  this version onto an older core.
- Uses core's live fetch and odds code: `SportsCore` inherits
  `SportsLiveFetchMixin` (`src.common.sports_live_fetch`).

### Removed
- This plugin's copies of core's live fetch and odds code on `SportsCore`:
  `_fetch_todays_games`, `_fetch_odds` and `_drain_odds_queue`.

No change in behaviour.

## [1.40.0] - 2026-10-12

### Changed
- Odds never hold up an update. They are asked for by one background worker
  per screen, and each line is drawn as soon as ESPN answers; before, an
  update waited up to 1.5 s for each game's odds (2 s for a live game), and a
  line that took longer appeared only at the next update: an hour later for an
  upcoming or recent game. A card can now draw once without its odds and gain
  them a moment later.
- Live scores are no longer held for 30 seconds: every live poll asks ESPN
  (every 15 s by default, so every other poll used to repeat the last one).
  The answer is kept under core's shared scoreboard key for the day, so
  odds-ticker reuses it; the old `<sport_key>_scoreboard_current` key is no
  longer read or written.
- `_fetch_todays_games` and `_fetch_odds` are now one body in all nine
  scoreboards, with the odds worker `_drain_odds_queue` beside them.

### Fixed
- A scoreboard answer with `"events": null` no longer raises out of the live
  fetch; it counts as no games.

The safety-harness fixture seeds the live scoreboard under the shared key;
its renders are unchanged.

## [1.39.0] - 2026-10-12

### Changed
- Requires LEDMatrix core 3.8.5 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_rankings.py`. The store refuses to install or update
  this version onto an older core.
- Uses core's rankings code: `SportsCore` inherits `SportsRankingsMixin`
  (`src.common.sports_rankings`).

### Removed
- This plugin's copies of core's rankings code on `SportsCore`:
  `_fetch_team_rankings`, `_choose_poll`, `_poll_season_ended`,
  `_load_division_team_ids`, `_ranked_positions`, `_is_ranked_game`,
  `_best_rank`, `_passes_other_filters`, and the constants
  `_NON_TOP_POLL_TYPES`, `_NON_TOP_POLL_NAMES`, `_DIVISION_GROUPS_BY_LEAGUE`,
  `_DIVISION_CACHE_TTL` and `_DIVISION_RETRY_SECONDS`.

No change in behaviour.

## [1.38.1] - 2026-10-12

### Changed
- `_fetch_team_rankings`, `_choose_poll`, `_load_division_team_ids`,
  `_passes_other_filters`, `_best_rank` and `_is_ranked_game` are now one body
  in all nine scoreboards, with `_ranked_positions` (ranks by team id, then
  abbreviation) and `_poll_season_ended` beside them; the college football
  division rosters are asked for the season year (July onward), and
  `_choose_poll` is written out in `sports.py`.

### Removed
- The standings-as-ranks branch of `_fetch_team_rankings`. Rankings are
  fetched only for leagues that publish a poll, and ESPN's standings endpoint
  returns no table, so it never ran.

No change on a board: this scoreboard's leagues publish no poll.

## [1.38.0] - 2026-10-09

### Changed
- Requires LEDMatrix core 3.8.4 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_rotation.py`. The store refuses to install or update
  this version onto an older core.
- Uses core's other-games rotation: `SportsCore` inherits
  `SportsRotationMixin` (`src.common.sports_rotation`).

### Removed
- This plugin's copies of core's other-games rotation on `SportsCore`:
  `_by_importance`, `_other_games_window`, `_advance_other_games_if_due`,
  `_rotate_other_games_on_display`, `_attach_odds_to_rotated_games` and
  `_rankings_loaded`.

No change in behaviour.

## [1.37.1] - 2026-10-09

### Fixed
- The other-games slice no longer skips a window of games when update() and
  the display advance it at the same moment: the advance now holds the games
  lock (ported from football-scoreboard).
- When no favourite is playing and the quality or division filters reject
  every other game, the fallback list now rotates every
  `other_rotation_interval_seconds` like any other slice. It used to move only
  when update() ran, then by several windows at once (ported from
  football-scoreboard).
- `_by_importance`, `_other_games_window`, `_advance_other_games_if_due`,
  `_rotate_other_games_on_display` and `_attach_odds_to_rotated_games` are now
  one body in all nine scoreboards. `_by_importance` asks
  `_rankings_loaded()`, which football-scoreboard overrides to count its
  rankings keyed by team id; the rotated-in odds fetch is skipped when there
  is no odds manager.

## [1.37.0] - 2026-10-05

### Changed
- Requires LEDMatrix core 3.8.2 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_favorites.py`. The store refuses to install or update
  this version onto an older core.
- Uses core's favourite matching: `SportsCore` inherits
  `SportsFavoritesMixin`, `SportsUpcoming` `SportsUpcomingFavoritesMixin` and
  `SportsRecent` `SportsRecentFavoritesMixin` (`src.common.sports_favorites`).
- `SportsCore._favorite_key` (the ESPN team id, because NRL
  abbreviations are not unique) stays; core's methods call it.

### Removed
- This plugin's copies of core's favourite matching:
  `SportsCore._is_favorite_game` and `_favorite_code`,
  `SportsUpcoming._select_games_for_display` and
  `SportsRecent._select_recent_games_for_display`.

No change in behaviour: every favourite-matching answer and every
safety-harness render is identical.

## [1.36.2] - 2026-10-05

### Fixed
- A favourite entered as "None" no longer matches every game whose team id is
  missing.
- Two games without an ESPN id are no longer taken for the same game, so
  favourites-only selection keeps both.
- `_is_favorite_game`, `_select_games_for_display` and
  `_select_recent_games_for_display` are now one body in all nine scoreboards.
  Each side of a game is named by `_favorite_key` and compared with
  `favorite_teams` stripped and upper-cased. Here `_favorite_key` is the ESPN
  team id, as before: NRL abbreviations collide (NEW, CAN), so an ambiguous
  one still matches nothing and is logged.

## [1.36.1] - 2026-10-05

### Fixed
- A board showing only its favourites' live games no longer wakes for other
  teams' games. The live loop handed every game on the scoreboard to core's
  idle back-off as a start to wake for, and each one holds the poll at the
  live update interval for 15 minutes, so on a busy slate the board fetched
  the whole scoreboard about every 30 s for games it then filtered out. Only
  games the live filter would show are offered now (football-scoreboard 3.18.7
  made the same change). Excluded teams' games are never offered. Boards
  showing every live game are unchanged.
  `test_kickoff_offer_follows_the_live_filter.py` covers the filter.

## [1.36.0] - 2026-10-05

### Changed
- Schedule windows are cached under core's shared ESPN scoreboard key
  (espn_scoreboard_cache_key, fetch service stage 2), so every plugin showing
  a league shares one fetch and one cached copy. The key this plugin used
  before is still read, so an upgrade serves the copy already on disk instead
  of refetching every league at once; a window that moves on a day deletes its
  copy from the day before. Requires LEDMatrix core 3.8.1.

## [1.35.0] - 2026-10-05

### Changed
- Requires LEDMatrix core 3.8.1 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_game_over.py`. The store refuses to install or update
  this version onto an older core.
- `SportsLive` inherits `SportsGameOverMixin` (`src.common.sports_game_over`)
  and keeps declaring `FINAL_PERIOD` (None).

### Removed
- `SportsLive._is_game_really_over`, this plugin's copy of core's game-over
  check.

No change in behaviour: every game-over answer and every safety-harness
render is identical.

## [1.34.3] - 2026-10-05

### Changed
- No change in behaviour. `SportsLive._is_game_really_over` is now one body in
  all nine scoreboards; each declares `FINAL_PERIOD`, the period from which a
  0:00 clock ends a game (None: the clock never does). Here it is None: the
  clock counts up.

## [1.34.2] - 2026-10-02

### Documentation
- README: `scroll_settings.scroll_speed` is documented with its real default,
  `50` px/s (it said `1.0`).
- README: the `game_limits` precedence note matches the code: a
  `game_limits` value changed from its default wins, otherwise the root key
  decides (it said `game_limits` wins whenever present).
- README: documents `odds_update_interval` (`3600` s),
  `live_odds_update_interval` (`60` s) and the full-screen
  `scroll_card.switch_show_date` / `switch_show_time` switches. No change in
  behaviour.

## [1.34.1] - 2026-10-01

### Changed
- Uses `src/common/sports_plugin_host.py`, `src/common/sports_live_scroll.py`, `src/common/sports_display_rules.py` and `src/common/sports_font_path.py`,
  which LEDMatrix core 3.8.0 ships. The core floor is unchanged.

### Removed
- `NrlScoreboardPlugin`'s Vegas weighting (`get_vegas_priority_weight`,
  `_favorite_team_is_live` and its scan helpers), the off-thread switch
  refresh (`_dispatch_switch_refresh`, `_SWITCH_REFRESH_MIN_GAP_SECONDS`),
  `get_vegas_content_type` and the dynamic-duration helpers
  (`_dynamic_feature_enabled`, `_get_total_games_for_manager`,
  `_build_manager_key`): it inherits `SportsPluginHostMixin`
  (`src.common.sports_plugin_host`).
- The live scroll strip's mid-cycle rebuild (`_live_scroll_needs_rebuild`,
  `_preserving_scroll_position`, the fingerprint helpers and the two
  `LIVE_SCROLL_REBUILD_*` constants): the plugin class inherits
  `SportsLiveScrollMixin` (`src.common.sports_live_scroll`).
  `LIVE_VOLATILE_FIELDS` stays here.
- `_card_option`, `_recent_date_text`, `_filtered_or_all`, `_effective_live_duration`: `SportsCore` inherits `SportsCardOptionsMixin` and `SportsGameRulesMixin`
  (`src.common.sports_display_rules`).
- `_resolve_font_path` in `sports.py` and `game_renderer.py`: imported from
  `src.common.sports_font_path` under the same name.

No behaviour change: the code is the same, and every safety-harness render,
scroll card and celebration golden is pixel-identical.

## [1.34.0] - 2026-09-30

### Added
- Live Vegas cards: in the Vegas ticker each game is its own card, and a card already scrolling across the panel updates in place when its game changes -- the score, the clock, FINAL -- instead of showing what it was when it was drawn. Only the card whose game changed is redrawn. A game that goes final keeps its card, now showing FINAL, until the recent list picks it up. Nothing changes outside Vegas, and get_vegas_content() is unchanged for older cores and multi-display sync.

### Changed
- Requires LEDMatrix core 3.8.0 (`ledmatrix_min_version` and `compatible_versions`), the first release with live Vegas elements (`src.common.sports_vegas`). The store refuses to install or update this version onto an older core.

## [1.33.0] - 2026-09-29

### Changed
- Requires LEDMatrix core 3.7.0 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_fetch.py`, `src/common/sports_celebration.py` and `src/common/sports_card_wrappers.py`. The store refuses to
  install or update this version onto an older core.

### Removed
- The score/win celebration drawing (`_draw_celebration_layout` and the
  palette, backdrop, scenery, confetti and crest steps behind it,
  `_fit_font`) and its colour helpers (`_logo_palette`, `_lift_color`,
  ...): `SportsLive` inherits `SportsCelebrationMixin`
  (`src.common.sports_celebration`). When to celebrate, the phrase and the
  scenery stay in this plugin.
- `SportsCore._fetch_season_directly`, `_background_fetches_espn_ranges`,
  `_needs_previous_day` and `_wants_live_odds`: `SportsCore` inherits
  `SportsFetchMixin` (`src.common.sports_fetch`).
- The `sports_card` delegations in `game_renderer.py`: `GameRenderer`
  inherits `SportsCardWrappersMixin` (`src.common.sports_card_wrappers`).

No behaviour change: the code is the same, and every safety-harness render
and celebration golden is byte-identical.

## [1.32.0] - 2026-09-29

### Changed
- Requires LEDMatrix core 3.6.1 (`ledmatrix_min_version` and
  `compatible_versions`). 3.6.0 is the first release that ships
  `src/common/favorite_team_check.py` and `src/common/sports_timezone.py`;
  3.6.1 is the first whose favourite-team check has the finished-season fix
  this plugin shipped in 1.31.2. The store refuses to install or update this
  version onto an older core.
- `nrl_timezone.py` is now a thin binding: `resolve_timezone_name()` and
  `resolve_timezone()` call core's `src.common.sports_timezone` with this
  plugin's label, write-back release and logger, as they already did on a
  3.6.x core.

### Removed
- `nrl_favorite_check.py`, the bundled copy of core's favourite-team check.
  `manager.py` imports `src.common.favorite_team_check` plainly; on a 3.6.x
  core the plugin already ran core's copy.
- The fallback resolver in `nrl_timezone.py`, kept for cores without
  `src.common.sports_timezone`.

No behaviour change on a 3.6.x core: the timezone chosen and every log
message are the same, and every safety-harness render is byte-identical.

## [1.31.1] - 2026-09-29

### Changed
- On a core that ships them, the favourite-team check and the timezone
  resolver run core's copies: `manager.py` imports `FavoriteTeamCheck` from
  `src.common.favorite_team_check`, and `nrl_timezone.py` resolves through
  `src.common.sports_timezone` with this plugin's values. Both core modules
  were promoted from this plugin's own `nrl_favorite_check.py` and
  `nrl_timezone.py`, which stay as the fallback on older cores (the floor
  stays 3.5.0).

No behaviour change: the timezone chosen and every log message are identical
on both paths, and every safety-harness render is byte-identical.

## [1.31.0] - 2026-09-28

### Changed
- Requires LEDMatrix core 3.5.0 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/espn_dates.py` and `src/common/sports_helpers.py`. The store
  refuses to install or update this version onto an older core.

### Removed
- `nrl_espn_dates.py`, the bundled copy of core's ESPN date-range helper.
  `src.common.espn_dates` is now imported plainly; on a 3.5.0 core the plugin
  already ran core's copy.
- `sports.py`'s private copies of the shared sports helpers: `_clamp_window`,
  `_clamp_seconds`, `_logo_needs_refresh` (imported from core under the same
  names) and `SportsCore`'s `_mode_customization`, `_setting_int`,
  `_reset_dwell_on_reentry`, `_next_switch_index`, `_spread_weighted_order`,
  `_odds_color` and `_upcoming_date_and_time_text` (inherited from core's
  `SportsHelpersMixin`). Core's bodies are identical.
- `SportsCore._get_weeks_data`. The override existed because older cores' mixin
  sent ESPN a raw date range; core 3.5.0's mixin fetches the same window
  through the same range-safe helper.

No behaviour change: every safety-harness render is byte-identical.

## [1.30.1] - 2026-09-28

### Removed
- Deleted the bundled `base_odds_manager.py` fallback. It could never run:
  core has shipped `src.base_odds_manager` since v3.0.0, below this plugin's
  3.4.0 floor, so odds already came from core's `BaseOddsManager`. The
  import is now plain.
- Deleted the unused `MLBAPIDataSource` and `NrlAPIDataSource`
  data source classes; nothing referenced them.

No behaviour change.

## [1.29.6] - 2026-09-28

### Changed
- Removed code that nothing called. No change in behaviour.

## [1.29.5] - 2026-09-28

### Fixed
- Scroll and Vegas cards follow the Display Options settings for records,
  rankings and odds. They read only the root keys, so a change made under
  Display Options reached the switch view but not a scrolling card.

## [1.29.4] - 2026-09-28

### Fixed
- Dynamic duration now sizes a slot from its games. get_cycle_duration read
  manager.games, which no manager has, so the per-game total was always 0; it
  now uses _get_games_from_manager, as afl-scoreboard does.

## [1.29.3] - 2026-09-28

### Fixed
- Scroll and Vegas cards now pick up saved settings without a restart:
  on_config_change rebuilt the managers but not the scroll display manager,
  which with its card renderer held the config it was built with. Rebuilt as
  football-scoreboard does.

## [1.29.2] - 2026-09-28

### Fixed
- Upcoming games now stay up for the configured per-game time. SportsUpcoming
  set game_display_duration = 15, so every upcoming game got 15 s whatever the
  setting said; it now reads upcoming_game_duration, as football, baseball and
  ufc do. The adapter already forwarded it. Only boards with a non-default
  value change: the default is 15 s, the value the code used.
- The league's 'Enable dynamic duration' switch now works.
  supports_dynamic_duration returned the per-mode switch whenever it was
  present, and the core fills its default (off) into every config, so the
  league switch was never read. The league switch now turns dynamic duration
  on for every mode; a mode switch still turns on just that mode.
- Settings on the main page are heard again: recent_games_to_show,
  upcoming_games_to_show, favorite_rotation_boost, the other-games limits and
  show_favorite_teams_only are also declared inside game_limits / filtering,
  and the adapter preferred those nested copies whenever present, which after
  the core's default fill is always. A nested value now wins only when it
  differs from its default, as display_options already did; otherwise the
  main-page value is used.

## [1.29.1] - 2026-09-28

### Changed
- Hides config controls that do nothing. update_interval_seconds is never
  read: every manager replaces it with its own live, recent or upcoming
  interval before anything uses it, and the core scheduler reads
  update_interval, not this key. The root show_ranking is hidden too: this
  league publishes no poll, so the badge was always empty and, because it
  replaces the record, turning it on erased the records Show Records draws.
  The league-level copy was hidden in the previous release; this copy still
  reached the switch view. No behaviour change: the keys stay declared, so
  saved configs still load, and a saved show_ranking keeps its value. README
  updated to match.

## [1.29.0] - 2026-09-24

### Changed
- **6 config control(s) that cannot affect anything are no longer drawn.**
  Each stays declared — `"x-display": "hidden"` — so a config already carrying
  it keeps validating and nothing is lost on upgrade; only the form control goes
  away.

  - `other_games_divisions` (×2) — the FBS / FCS / Other checkboxes. ESPN
    publishes those group rosters for **college football and nothing else**
    (`_DIVISION_GROUPS_BY_LEAGUE`), so here the lookup resolves nothing, the
    filter fails open, and no combination of boxes could change one game.
  - `other_games_min_quality` (×2) — "ranked" needs a poll. Without one the
    rank table stays empty and the check fails open, so the setting has
    exactly one meaningful value.
  - `display_options.show_ranking` (×1) — **worse than inert.** The rank table
    is always empty without a poll, and the badge *replaces* the record — so
    ticking it silently erased the records `show_records` was drawing.
  - `scroll_settings.scroll_delay` (×1) — its own description has read "Kept
    so saved configs still load; ignored" for releases, yet it was still an
    editable number. `scroll_speed` is the only pacing control.

### Fixed
- **The rankings fetch ran on leagues that publish no poll.**
  `_league_has_rankings` gated the quality-filter call site but not the
  `show_ranking` ones, so ticking Show Ranking on the NRL sent two requests an
  hour to endpoints that cannot answer. The gate moved to the top of
  `_fetch_team_rankings`, where it covers every caller and cannot drift apart
  again.

  Which leagues have a poll is **measured, not assumed** — ESPN's `/rankings`
  was probed for every scoreboard league on 2026-09-24. college-football (125
  teams), men's and women's college basketball (50 each), college hockey (4/5)
  and college lacrosse (28/33) answer 200 with real poll blocks; every
  professional league answers 404, and so does college baseball.

## [1.28.0] - 2026-09-20

### Added
- **The goal and win celebration is drawn in the scoring team's colours.**
  Read from the team's own logo rather than from a colour table, so it covers
  every team the feed names. The screen picks two colours out of the crest:
  its largest area becomes a dark gradient behind everything, and its most
  legible saturated colour becomes the banner, the glowing score digits and
  the confetti. A sunburst sits behind a winner; a goal gets diagonal
  team-colour stripes.
- **Team-coloured confetti**, seeded from the game so the same goal always
  falls the same way.
- Two advanced settings, both `true` by default: `celebration_team_colors`
  and `celebration_confetti`.

### Fixed
- **The celebration's animation now actually animates.** The old screen
  flashed its background at 2.5 Hz and toggled the score highlight between two
  colours at 4 Hz. Unless a league is in `scroll` mode the core redraws this
  plugin once a second (its high-FPS loop is reserved for plugins that scroll
  or declare `needs_high_fps`), so both effects were sampled far below their
  rate and aliased into a colour that changed at random. The score now glows
  on a continuous ramp, and every frame across the window is a finished card.
- **The banner is no longer clipped in the opening frame.** It slid down into
  place from `y=-3`, so a board sampling once a second could catch its only
  frame with the top row of the text cut off. It fades from white into the
  team colour instead, which cannot clip.
- **The score no longer runs off the bottom of a tall panel.** Ported from
  football-scoreboard 3.9.2 (#338), which scaled the score font with the panel
  and then lifted it by the measured ink when it would clip; this lineage's
  copy of the celebration still placed it at a fixed offset sized for the old
  8px face.
- **The plugin asks the core for its high-FPS loop while a celebration is on
  screen** (`needs_high_fps`), so a goal that arrives while another plugin is
  showing gets a smooth celebration rather than a stepped one. Scrolling
  boards behave exactly as before.

## [1.27.1] - 2026-09-17

### Changed
- **The bundled ESPN date helper fetches its chunks concurrently.** Since ESPN
  began rejecting `dates=YYYYMMDD-YYYYMMDD`, a season is fetched as one request
  per month, and a month over the 500-event cap becomes one per day -- about
  130 requests for four busy months of college baseball, previously issued one
  at a time (17.7s on a Pi 4; 2.6-3.3s now). This does not change the
  `update() timed out` lines some boots log: those are core's shared 20s
  startup budget running out, and the data still lands a tick later.
  Measured on a Pi 4 against live ESPN with run order alternated: one college-baseball month 5.3s before, 1.5-1.8s after; two
  capped months (63 requests, 3101 events) 6.4-7.5s before, 1.1-2.1s after.
  Same requests, same events, and merged events keep their existing order.
  A truncated month is dropped as soon as it is seen, so peak memory during a
  cold season fetch rises about 16 MB rather than 43 MB.
  Synced from LEDMatrix core ChuckBuilds/LEDMatrix#596.

## [1.27.0] - 2026-09-16

### Added
- **Live games poll at the live interval.** The plugin implements
  `get_update_interval()`: while a game is in progress the core calls `update()`
  every `live_update_interval` seconds instead of at the static interval (the
  manifest's 60s, or `update_interval_seconds` where the manifest declares
  none). With nothing live it returns no opinion, so the idle cadence is
  unchanged. The Vegas cards and modes not on screen no longer lag behind the
  score.

### Changed
- **Requires LEDMatrix core 3.4.0**, the first release that consults
  `get_update_interval()` (ChuckBuilds/LEDMatrix#555).
- **`scroll_settings.scroll_delay` is documented as ignored.** It never affected
  scrolling (frames are paced to the panel refresh and `scroll_speed` sets the
  speed) but was described as a smoothness knob. The key stays declared so saved
  configs keep loading.

### Fixed
- **Scroll mode no longer freezes while a fetch runs.** The per-frame live
  refresh ran `manager.update()` on the render thread, so when a fetch was due
  the marquee stalled for the whole ESPN request. It is handed to a worker
  thread (one per manager at a time, at least 5s apart; the manager's own
  interval still decides whether anything is fetched).

## [1.26.3] - 2026-09-16

### Fixed
- **Scores and schedules load again after ESPN stopped accepting date
  ranges.** Since 2026-09-15 ESPN answers `dates=YYYYMMDD-YYYYMMDD` scoreboard
  queries with `400 Bad Request` for every sport. Today's games, the
  lookback/lookahead window and the season schedule are all ranges, so the
  NRL boards logged `400 Client Error` and showed nothing. A rejected
  range is now fetched by `fetch_espn_scoreboard` (`nrl_espn_dates.py`, a
  copy of LEDMatrix core's `src/common/espn_dates.py`) as whole months plus the
  days at either end, which cover the window exactly: a season is 8 to 12
  requests. A month that comes back at ESPN's 500-event cap is re-fetched day by
  day, and after one rejection ranges go straight to chunks for 6 hours.
- **`limit=1000` silently truncated results.** Above 500 ESPN returns a short
  list with no error (college football: 25 of 68 games for one Saturday).
  Scoreboard requests now send at most 500.
- **Older cores.** A core whose background service cannot fetch ranges (before
  ChuckBuilds/LEDMatrix#591 added `handles_espn_date_ranges`) would send the
  season range to ESPN as-is, so the plugin fetches the season itself during
  `update()` instead. `SportsCore._get_weeks_data` is carried here for the same
  reason.

## [1.26.2] - 2026-09-14

### Fixed
- **Hardening: the live "looks finished" check no longer raises on a None or
  non-string period text.** `game.get("period_text", "").lower()` only
  defaults a missing key, so a `None` value raised, and `SportsLive.update()`
  does not catch it. The NRL parser never produces one today. Such values are
  now treated as empty / period 0; the end-of-game rule is unchanged.

## [1.26.1] - 2026-09-14

### Fixed
- A root `show_records` / `show_ranking` / `show_odds` you changed is no
  longer overridden by the `display_options` copy of the same toggle still at
  its default. The web UI saves defaults into both blocks, and the adapter read
  `display_options` first. A changed `display_options` value still wins. Same
  precedence as afl-scoreboard.

## [1.26.0] - 2026-09-14

### Added
- `scroll_card.switch_show_date` / `switch_show_time`: the full-screen
  upcoming scorebug's own date/time toggles (football #342). The scroll card's
  `show_date` / `show_time` no longer blank it.
- `odds_update_interval` / `live_odds_update_interval` are declared in the
  schema and forwarded to the managers (the code already read them).

### Fixed
- Newcastle/Warriors ("NEW") and Canberra/Canterbury ("CAN") no longer share a
  logo: files are `<ABBR>_<team id>.png` and caches are keyed by team id. The
  old `<ABBR>.png` is still used until the per-team file has downloaded.
- Postponed, cancelled and suspended fixtures no longer show on Recent as
  "Final 0-0": a game is final only when ESPN marks it completed.
- Full-screen odds step down a row instead of overprinting the top-row status
  text when only an O/U is present; a home spread of 0.0 is no longer treated
  as missing.
- A failed logo shows "Logo Error" instead of a black panel.
- Upcoming is trimmed to `schedule_lookahead_days`; a mode retaking the panel
  gives its current card a full dwell (football #345).
- Games rotated into the other-games slice get odds (football #343).
- Vegas rebuilds its own slate when the games change, without calling update().
- A cached "no odds" marker is a cache hit, not a refetch.
- Decoded logo caches are bounded (core #559).
- Scroll card with rankings and records on: an unranked team shows its record.
- A config `Infinity` no longer crashes manager init; a string or null
  `other_games_divisions` no longer blanks the plugin; `test_mode` reaches the
  managers.
- The core floor stays at 3.3.0. `sports.py` imports `src.common.sports_shared`,
  which first shipped in core v3.3.1, but that release still reports
  `__version__ = "3.3.0"`, so a 3.3.1 floor would refuse every current core.

### Changed
- Behaviour change: `scroll_card.show_date` / `show_time` no longer hide the
  date and time on the full-screen upcoming scorebug (they did since #336). A
  config that turned them off shows the date/time there again; turn off
  `switch_show_date` / `switch_show_time` to hide them.

### Fixed
- **Favorite game turns shows up in the web UI.** Also lists the root-level favorite_rotation_boost in x-propertyOrder: the previous release declared it but left it out of the order, so the web UI's config form never rendered the field (caught by scripts/test_property_order_coverage.py).

## [1.25.0] - 2026-09-14

### Added
- **Favorite games get extra turns in switch mode.** New game-limit setting
  `favorite_rotation_boost` (1-5, default 1): a favorite team's recent or
  upcoming card gets that many turns per rotation for every one turn other
  cards get, its extra turns spread evenly around the loop and kept apart
  whenever enough other cards remain to separate them. Previously only live
  games could weight favorites.

  Existing configs are unaffected: at the default of 1 every card is shown
  once per rotation, in the same order as before.

## [1.24.1] - 2026-09-14

### Fixed
- **Switch mode refreshes its managers before it draws them.**
  The switch path went straight to manager.display(), so it showed whatever the
  last background plugin.update() left behind -- baseball, basketball, football,
  hockey and lacrosse have called _ensure_manager_updated() unconditionally in
  _try_manager_display() all along, and these three had no equivalent. Measured
  with no background update at all: afl's switch mode made zero draw-time
  refreshes and the panel stayed frozen for ten simulated minutes, while
  baseball's picked the score up in thirty seconds. It is invisible at the 60s
  default and an hour stale for anyone who raises update_interval -- and unlike
  baseball/football, which declare update_interval in their manifest and so
  override any config value, these three declare none, which is what makes the
  config value apply and the slow case reachable. A stale manager also reads as
  having nothing to show, so a league with a live game could be skipped from the
  rotation entirely; the refresh therefore runs before the candidate managers
  are read, not after. _ensure_manager_updated() is interval-guarded, so on
  frames where no refresh is due this costs two getattrs and a comparison.
  Pinned by a test that asserts the wiring structurally as well as behaviourally
  -- deleting the call leaves every behavioural check passing while the panel
  silently goes stale, which is how this survived in three plugins.

The refresh is dispatched to a daemon thread rather than run inline, so a due fetch never stalls the render thread: at most one refresh per manager runs at a time, dispatches for a manager are at least 5s apart, and each manager's own update interval still decides whether anything is fetched.

## [1.24.0] - 2026-09-11

### Added
- **Style each card separately.** Font, size, colour and position for the
  score, clock, team abbreviation, status, detail, odds and ranking can now
  differ between the live, upcoming and recent cards. Set them under
  "Per-Mode Overrides" in the plugin's settings; anything left blank follows
  the settings above it, so a single change applies to one card and leaves
  the others alone.

  Existing configs are unaffected: with no per-mode overrides set, every card
  renders exactly as before -- verified against the golden images at all
  eight panel sizes.

## [1.23.1] - 2026-09-11

### Fixed
- **Live score updates now actually reach the scrolling strip.**
  1.41.0 added the rebuild-on-change machinery but wired it in the wrong order,
  which left it inert: the rebuild decision is computed by fingerprinting the
  live managers' cached games, and the only call that refreshed those managers
  (_ensure_manager_updated) sat INSIDE the block that decision gates. So once
  the first strip was built nothing refreshed the data, the fingerprint could
  never change, and the block never ran again -- the same frozen-until-restart
  symptom the previous release set out to fix. Switch mode was never affected
  because _try_manager_display() refreshes unconditionally on every pass; scroll
  mode now gets the same guarantee, refreshing the live managers before it
  fingerprints them. _ensure_manager_updated() is itself interval-guarded, so on
  frames where no refresh is due this costs two getattrs and a comparison.
  Ported across all eight scoreboards in one change, per CLAUDE.md non-
  negotiable #7, and pinned by a test that asserts the ordering structurally --
  reversing the two lines leaves every behavioural test passing while the panel
  silently freezes.

## [1.23.0] - 2026-09-10

### Fixed
- **Live games now reach the scrolling strip mid-cycle.**
  The strip was rendered once per scroll cycle and _scroll_prepared was cleared
  only when the cycle completed, so a score changed while the marquee was
  running stayed frozen in the pixels until it finished -- minutes, for a long
  game list. Restarting the display forced a rebuild, which is the workaround
  users were finding. The strip is now rebuilt when anything the card draws
  changes, keeping scroll_position and total_distance_scrolled so the marquee
  does not snap back to the start and the cycle still completes on schedule. The
  game clock deliberately does not trigger a rebuild -- it ticks every second
  and re-rendering every card that often is the whole frame budget on a Pi --
  and rebuilds are floored at 5s so a large slate cannot thrash. Ported across
  all eight scoreboards in one change, per CLAUDE.md non-negotiable #7. Rebuild
  frequency is self-limiting: the floor between rebuilds scales with what the
  last one actually cost, so the marquee never spends more than about 5% of its
  time frozen re-rendering. Measured on a Pi 4, a strip rebuild takes 29ms for
  one game and 463ms for fifteen; a fixed floor would have been fine for the
  first and wrong for the second. Sports whose period label embeds the clock
  (afl, nrl, soccer build it as "<period> <clock>") exclude period_text from the
  rebuild trigger too, or they would rebuild every second; the numeric period is
  a separate field and still catches a quarter/half change. Also fixes the
  rebuild-cost bookkeeping being keyed differently from where it is read, which
  left the duty-cycle cap inert in most plugins.
## [1.16.3] - 2026-09-01

### Fixed
- **Recent games now get their odds.** `SportsUpcoming` fetches odds for the games that survive selection and `SportsLive` fetches them per included game — the Recent screen never fetched them at all, so its "odds if available" renderer never had anything attached and every final rendered bare. `update()` now fetches odds for the selected finals, exactly as Upcoming does; ESPN keeps a completed game's closing line on the same endpoint, so a final is as answerable as an upcoming game. Same fix as football-scoreboard 2.29.3 — which only surfaced there because football's display-path rotation attached odds to rotated-in finals by accident; this plugin has no such rotation, so its finals were bare in every configuration. Pinned by `test_recent_games_get_odds.py`.
