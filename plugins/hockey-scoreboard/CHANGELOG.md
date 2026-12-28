# Changelog

## [1.56.1] - 2026-12-28

### Fixed
- Detroit, Hamilton, San Jose and Las Vegas (PWHL) show their own team logos.
  The plugin shipped the league's placeholder badges for these four, and a
  bundled file is never re-downloaded. The Detroit and Hamilton marks are
  wide wordmarks, so they are padded to draw no wider than the other crests on
  the full-screen cards.

## [1.56.0] - 2026-12-24

### Added
- IIHF World Junior Championship: Recent, Upcoming and Live modes
  (`wjc_recent`, `wjc_upcoming`, `wjc_live`), off by default, with country
  flags, a favorite-countries picker, live priority and goal and win
  celebrations. ESPN does not carry the tournament, so games come from the
  IIHF's own feed. It has no running clock: a live game shows the period and
  the time left at the latest play. Playoff games appear once both teams are
  known.

### Fixed
- OHL and PWHL records show on the full-screen cards. The hidden rankings
  setting is on by default and replaced them with nothing, as neither league
  has rankings.

## [1.55.6] - 2026-12-22

### Fixed
- Betting odds can now be moved: new Betting Odds x/y offsets under
  Customization > Layout, applied on the full-screen scorebug. The default
  position is unchanged.

## [1.55.5] - 2026-12-20

### Fixed
- A team with no logo file no longer replaces its scroll/Vegas card with one
  line of text ("AWAY@HOME" or "Logo Error"): the card draws as usual, score
  and clock included, with the team's abbreviation where its logo would be
  (ChuckBuilds/LEDMatrix#808). A logo LEDMatrix does not ship is now fetched
  in the background as soon as the game is read, as football-scoreboard
  does, so a board that only scrolls gets it too; teams ESPN has no logo for
  get core's placeholder (ChuckBuilds/LEDMatrix#809).

## [1.55.4] - 2026-12-04

### Changed
- Settings tooltips corrected to match what each setting does; settings that
  have no effect are hidden from the web UI (saved configs still load). No
  behavior change.

## [1.55.3] - 2026-12-03

### Changed
- `recent_games_to_show` / `upcoming_games_to_show` help text now matches what the setting does: a count per favorite with the
  favorites-only toggle on, a total shared across favorites (plus other games)
  with it off, and a league-wide total with no favorites. No behavior change.

## [1.55.2] - 2026-11-18

### Changed
- "No game data available" (a live screen with no game on, which is normal)
  is logged at debug instead of as a warning every 5 minutes, as
  basketball-scoreboard already does.

## [1.55.1] - 2026-11-04

### Fixed
- A logo set to Logo Size `0.67` or below stays inside the panel's width as
  well as its height. `0.67` is a shade over 1/1.5, so the width box was
  1.005x the panel (257 px on a 256-wide panel) and a very wide mark lost an
  edge column despite "fits the panel". The default size is unchanged.

## [1.55.0] - 2026-11-04

### Added
- Logo Size (`customization.layout.home_logo.scale` / `away_logo.scale`,
  Advanced): sizes the home and away logos on the live, recent and upcoming
  cards. 1.0 is the classic 1.5x-panel logo that bleeds off the edges; 0.67
  fits the logo to the panel height, and below that leaves a margin. The
  outward push that runs each logo off its side eases to nothing as the logo
  shrinks to fit, so a fitted logo is drawn whole. Unset renders exactly as
  before.

## [1.54.2] - 2026-11-04

### Fixed
- With dynamic duration on, every turn after a mode's first shows all of its
  games again. The plugin now overrides `reset_cycle_state()`, which the
  display controller calls each time a different dynamic mode takes the
  panel, and clears the per-game progress there (as basketball, soccer, afl
  and nrl do). Before, the hook fell through to the base no-op and the
  plugin's own new-cycle check never fires for granular modes such as
  `nhl_recent`, so after the first full turn the cycle read as complete at once
  and every later turn ended at the minimum duration just after flashing its
  second game.

## [1.54.1] - 2026-11-03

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

## [1.54.0] - 2026-10-19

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

## [1.53.0] - 2026-10-13

### Changed
- One rule decides whether a game is final in every scoreboard: state "post",
  not marked uncompleted, and not postponed, canceled, suspended, abandoned,
  delayed or a pending forfeit or no-contest. A forfeit is a result.
- A finished game whose feed omits ESPN's `completed` flag is final (judged on
  its state and status); it used to stay off Recent.
- A start time without a UTC offset is read as UTC, like every other
  scoreboard (it was read as US Eastern, four or five hours off).
- Scores are always whole-number text: a feed that sends 21, "21.0" or
  {"value": 21} shows 21, and a missing or empty score shows 0 (it used to
  show nothing, or the raw value).
- A game at halftime reads "HALF" (it read the period, e.g. "P2"), as in every
  scoreboard.
- The game's unread `broadcast` metadata is always text.
- `_extract_game_details_common`, which builds the game every screen draws, is
  now one body in all nine scoreboards, with its helpers `_status_is_final`,
  `_score_text`, `_team_logo_url`, `_extract_team_record` and the
  `_logo_filename` seam beside it.

### Fixed
- A game ESPN reports as suspended, canceled or abandoned while still "in
  progress" leaves the live screen.
- Team records also come from the team-schedule shape
  (`record[0].displayValue`), so a record that feed carries is shown.
- A team's logo URL is its `logo`, else the first of its `logos` (so a team
  without `logo` can still have its badge downloaded).
- A competitor without its own `id` takes its team's, so the game is still
  shown (it was dropped).

## [1.52.0] - 2026-10-13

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

## [1.51.0] - 2026-10-12

### Changed
- Odds never hold up an update. They are asked for by one background worker
  per screen, and each line is drawn as soon as ESPN answers; before, an
  update waited for each game's odds in turn, up to 5 s a game when ESPN was
  slow. A card can now draw once without its odds and gain them a moment
  later.
- `_fetch_todays_games` and `_fetch_odds` are now one body in all nine
  scoreboards, with the odds worker `_drain_odds_queue` beside them.

### Fixed
- A scoreboard answer with `"events": null` no longer raises out of the live
  fetch; it counts as no games.
- Without an odds manager the odds request is skipped with a DEBUG line
  instead of an ERROR on every update.

Otherwise unchanged: this plugin already asked ESPN on every live poll.

## [1.50.0] - 2026-10-12

### Changed
- Requires LEDMatrix core 3.8.5 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_rankings.py`. The store refuses to install or update
  this version onto an older core.
- Uses core's rankings code: `SportsCore` inherits `SportsRankingsMixin`
  (`src.common.sports_rankings`).
- `dynamic_team_resolver.py` calls core's `choose_top_division_poll`
  instead of its own `_choose_poll` and poll constants. Its DEBUG line for
  a skipped block now names the sport.

### Removed
- This plugin's copies of core's rankings code on `SportsCore`:
  `_fetch_team_rankings`, `_choose_poll`, `_poll_season_ended`,
  `_load_division_team_ids`, `_ranked_positions`, `_is_ranked_game`,
  `_best_rank`, `_passes_other_filters`, and the constants
  `_NON_TOP_POLL_TYPES`, `_NON_TOP_POLL_NAMES`, `_DIVISION_GROUPS_BY_LEAGUE`,
  `_DIVISION_CACHE_TTL` and `_DIVISION_RETRY_SECONDS`.

No change in behaviour.

## [1.49.0] - 2026-10-12

### Changed
- The rank badge no longer shows a poll from a season that has ended. ESPN
  keeps serving its last poll between seasons (in October, college
  basketball's is still April's final poll); once the poll's own season is
  over the badge is left off, and the "ranked" other-games filter allows every
  game, as it does when no poll has loaded, until the new season's first poll
  appears.
- Ranked games are matched by ESPN team id as well as abbreviation (ported
  from football-scoreboard), so a team that only shares a ranked team's
  abbreviation no longer counts as ranked for the "ranked" other-games filter
  or the other-games order. The rank badge still reads the abbreviation.
- `_fetch_team_rankings`, `_choose_poll`, `_load_division_team_ids`,
  `_passes_other_filters`, `_best_rank` and `_is_ranked_game` are now one body
  in all nine scoreboards, with `_ranked_positions` (ranks by team id, then
  abbreviation) and `_poll_season_ended` beside them; the college football
  division rosters are asked for the season year (July onward), and
  `_choose_poll` is written out in `sports.py`.

## [1.48.0] - 2026-10-09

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

## [1.47.1] - 2026-10-09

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

## [1.47.0] - 2026-10-08

### Fixed
- PWHL Las Vegas is `VEG` in the feed's 2026-27 preseason and `VGS` in the
  regular season. 1.46.0 documented `VEG`, which would have matched no
  regular-season game. Games and favourites (and excluded teams) now go through
  one alias table, so either spelling arrives as `VGS`.
- OHL and PWHL live clocks read `M:SS`. HockeyTech sends `00:00`, which core's
  game-over check never read as zero, so a decided game at the horn stayed live
  until the feed said final. Clocks also lose their leading zero (`7:12`).

### Changed
- PWHL favourites are a 12-team checklist instead of free text, checked
  against HockeyTech's regular-season roster by
  `scripts/check_team_pickers.py`.
- PWHL crests ship with the plugin in `assets/pwhl_logos/` (trimmed, 128 px).
  OHL and PWHL logos are downloaded at full size; the PWHL feed names a 50x50
  thumbnail, and logos are only ever scaled down to fit a panel.
- The schedule cache is read at core's default age (the same 300 s), so the
  safety harness's seeded copy is used instead of a live fetch.

### Tests
- The safety harness seeds a PWHL schedule and renders PWHL Recent and Upcoming
  at every size.
- `test_pwhl_feed.py`: the clock, the Las Vegas alias, a shipped crest for every
  picker team, goal and win celebrations through live polls, and the settings
  drawn.

### Removed
- A dead first definition of `_get_manager_for_league_mode` in `manager.py`,
  shadowed by the later one.

## [1.46.0] - 2026-10-07

### Added
- **OHL and PWHL.** Two new leagues, off by default, each with Recent,
  Upcoming and Live modes: `ohl_recent`, `ohl_upcoming`, `ohl_live`,
  `pwhl_recent`, `pwhl_upcoming`, `pwhl_live`. Config blocks `ohl` and `pwhl`
  carry the same keys as the NCAA blocks.
- `HockeyTechDataSource` (`data_sources.py`). ESPN does not carry either league
  (its scoreboard answers 400), so their games come from HockeyTech's public
  `modulekit` scorebar -- the feed the leagues' own websites use -- adapted to
  ESPN's event shape: `GameStatus` 1/2/3/4 map to pre / in / post (3, the
  unofficial final, counts as final), intermission to `STATUS_END_PERIOD`,
  postponed and cancelled games to statuses that are never a result, overtime
  to period 4 and a shootout or second overtime to period 5, and records to
  `W-L-OTL` with shootout losses folded into OTL. Everything after the fetch
  (extraction, selection, switch and scroll rendering, celebrations, Vegas) is
  shared with the ESPN leagues.
- `hockeytech_managers.py`, `ohl_managers.py`, `pwhl_managers.py`. The
  Recent/Upcoming window is fetched at most every five minutes and shared by
  both managers; Live asks for today's games on every live poll. A failed
  fetch keeps the last copy on screen. Out of season the feed answers with the
  league's last and next games whatever window is asked for, so games outside
  the schedule window are dropped.
- `<league>.hockeytech_key` (advanced) overrides the public feed key.
- Team logos download from the feed's own URLs into `assets/sports/ohl_logos`
  and `assets/sports/pwhl_logos`.

### Not available for OHL/PWHL
- Odds, rankings, shots on goal, power play, the goal scorer card and game
  activity pop-ups: the scorebar carries none of the data and there is no
  ESPN summary to read. Their settings are hidden in the OHL and PWHL blocks
  (still declared, so saved configs validate); odds and shots on goal are also
  forced off in the managers, and the rest have no data to act on.
  The favorite-team diagnostic skips both leagues, as it checks against ESPN.

## [1.45.0] - 2026-10-05

### Changed
- Requires LEDMatrix core 3.8.2 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_favorites.py`. The store refuses to install or update
  this version onto an older core.
- Uses core's favourite matching: `SportsCore` inherits
  `SportsFavoritesMixin`, `SportsUpcoming` `SportsUpcomingFavoritesMixin` and
  `SportsRecent` `SportsRecentFavoritesMixin` (`src.common.sports_favorites`).

### Removed
- This plugin's copies of core's favourite matching:
  `SportsCore._is_favorite_game` and `_favorite_code`,
  `SportsUpcoming._select_games_for_display` and
  `SportsRecent._select_recent_games_for_display`.

No change in behaviour: every favourite-matching answer and every
safety-harness render is identical.

## [1.44.2] - 2026-10-05

### Fixed
- A favourite team entered in lower case or with spaces around it ("bos", "
  BOS ") now counts as a favourite on the Upcoming and Recent screens,
  favourites-only included, and gets the live favourite boost and dwell. The
  live screen's favourites-only filter still compares the exact abbreviation.
- Two games without an ESPN id are no longer taken for the same game, so
  favourites-only selection keeps both.
- `_is_favorite_game`, `_select_games_for_display` and
  `_select_recent_games_for_display` are now one body in all nine scoreboards.
  Each side of a game is named by `_favorite_key` and compared with
  `favorite_teams` stripped and upper-cased.

## [1.44.1] - 2026-10-05

### Fixed
- A board showing only its favourites' live games no longer wakes for other
  teams' games. The live loop handed every game on the scoreboard to core's
  idle back-off as a start to wake for, and each one holds the poll at the
  live update interval for 15 minutes, so on a busy slate the board fetched
  the whole scoreboard about every 30 s for games it then filtered out. Only
  games the live filter would show are offered now (football-scoreboard 3.18.7
  made the same change). Excluded teams' games are never offered. Boards
  showing every live game are unchanged. Replaying Saturday 2026-10-03 under
  frozen time (09:00-03:00 ET, NHL preseason): favourite LA (one 22:00 game)
  645 -> 513 scoreboard requests, 12.7 -> 10.1 MB on the wire (192 -> 155 MB
  decoded). Show-all: the same requests and the same games shown.
  `test_kickoff_offer_follows_the_live_filter.py` covers the filter.

## [1.44.0] - 2026-10-05

### Changed
- Schedule windows are cached under core's shared ESPN scoreboard key
  (espn_scoreboard_cache_key, fetch service stage 2), so every plugin showing
  a league shares one fetch and one cached copy. The key this plugin used
  before is still read, so an upgrade serves the copy already on disk instead
  of refetching every league at once; a window that moves on a day deletes its
  copy from the day before. Requires LEDMatrix core 3.8.1.
- The live poll also leaves today's scoreboard under that key (it still asks
  ESPN on every poll), so odds-ticker reuses it instead of fetching the same
  day again.

## [1.43.0] - 2026-10-05

### Changed
- Requires LEDMatrix core 3.8.1 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/sports_game_over.py`. The store refuses to install or update
  this version onto an older core.
- `SportsLive` inherits `SportsGameOverMixin` (`src.common.sports_game_over`)
  and keeps declaring `FINAL_PERIOD` (3).

### Removed
- `SportsLive._is_game_really_over`, this plugin's copy of core's game-over
  check.

No change in behaviour: every game-over answer and every safety-harness
render is identical.

## [1.42.5] - 2026-10-05

### Fixed
- A win celebration can take the live-priority slot. A win fires as the
  game goes final, so the game has already left the live list:
  `has_live_content()` reported the celebration but `get_live_modes()`
  returned no mode for it. `get_live_modes()` now returns a celebrating
  league's live mode (NHL and NCAA men's and women's hockey), once, and only for a
  league that is enabled with `live_priority` on; `has_live_content()`
  applies the same `live_priority` gate.

## [1.42.4] - 2026-10-05

### Fixed
- A game level at 0:00 at the end of the third period (or of an overtime)
  stays on the live display through the break instead of leaving it as if
  over; it leaves when ESPN calls it final, as a game that really ends tied
  does. `SportsLive._is_game_really_over` is now one body in all nine
  scoreboards; each declares `FINAL_PERIOD`, the period from which a 0:00
  clock ends a game (None: the clock never does). Here it is 3.

## [1.42.2] - 2026-10-02

### Documentation
- README: documents `<league>.update_intervals.live_odds` (`60` s) and the
  full-screen `scroll_card.switch_show_date` / `switch_show_time` switches,
  and says `show_date` / `show_time` apply to the scroll and Vegas cards.
- `requirements.txt`: dropped a stale note about a `base_classes.py` the
  plugin no longer ships. No change in behaviour.

## [1.42.1] - 2026-10-02

### Changed
- The `has_live_content() returning ...` summary is logged at INFO only
  when the answer changes. The once-a-minute re-log of an unchanged answer
  is now DEBUG: at INFO it was a persistent-journal line a minute, each one
  an SD-card write, for as long as the device ran.

## [1.42.0] - 2026-10-01

### Added
- `<league>.celebration_goal_light` (off by default): a flashing goal light in
  the goal takeover. A pixel-art rink beacon in the scoring team's colour sits
  beside its crest, its reflector sweeping the lens while striped beams fan
  out either side. Goals only; needs a panel at least 256 wide and 48 tall.
  Drawn by `hockey_goal_light.py` over the frame core draws.

## [1.41.0] - 2026-10-01

### Changed
- Game-activity pop-ups draw on 32- and 48-row panels, not only 64 and up.
  The banner takes the scorebug's bottom row (the shot line), which on a
  32-row panel sits below the score, so the score is never covered. The line
  fits itself to the width: a 128x32 shows the whole line, a 96x48 drops the
  long label, a 64x32 also drops the clock. Panels under 32 rows are still
  left alone. Nothing changes unless `show_game_activity` is on.

## [1.40.1] - 2026-10-01

### Changed
- Uses `src/common/sports_plugin_host.py`, `src/common/sports_live_scroll.py`, `src/common/sports_display_rules.py` and `src/common/sports_font_path.py`,
  which LEDMatrix core 3.8.0 ships. The core floor is unchanged.

### Removed
- `HockeyScoreboardPlugin`'s Vegas weighting (`get_vegas_priority_weight`,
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

## [1.40.0] - 2026-09-30

### Added
- Live Vegas cards: in the Vegas ticker each game is its own card, and a card already scrolling across the panel updates in place when its game changes -- the score, the clock, FINAL -- instead of showing what it was when it was drawn. Only the card whose game changed is redrawn. A game that goes final keeps its card, now showing FINAL, until the recent list picks it up. Nothing changes outside Vegas, and get_vegas_content() is unchanged for older cores and multi-display sync.

### Changed
- Requires LEDMatrix core 3.8.0 (`ledmatrix_min_version` and `compatible_versions`), the first release with live Vegas elements (`src.common.sports_vegas`). The store refuses to install or update this version onto an older core.

## [1.39.0] - 2026-09-29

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

## [1.38.0] - 2026-09-29

### Changed
- Requires LEDMatrix core 3.6.1 (`ledmatrix_min_version` and
  `compatible_versions`). 3.6.0 is the first release that ships
  `src/common/favorite_team_check.py` and `src/common/sports_timezone.py`;
  3.6.1 is the first whose favourite-team check has the finished-season fix
  this plugin shipped in 1.37.3. The store refuses to install or update this
  version onto an older core.
- `hockey_timezone.py` is now a thin binding: `resolve_timezone_name()` and
  `resolve_timezone()` call core's `src.common.sports_timezone` with this
  plugin's label, write-back release and logger, as they already did on a
  3.6.x core.

### Removed
- `hockey_favorite_check.py`, the bundled copy of core's favourite-team check.
  `manager.py` imports `src.common.favorite_team_check` plainly; on a 3.6.x
  core the plugin already ran core's copy.
- The fallback resolver in `hockey_timezone.py`, kept for cores without
  `src.common.sports_timezone`.

No behaviour change on a 3.6.x core: the timezone chosen and every log
message are the same, and every safety-harness render is byte-identical.

## [1.37.2] - 2026-09-29

### Fixed
- Test fixture only, no runtime change. The harness made 16 live ESPN
  scoreboard requests per run: the always-instantiated live manager fetched
  today's games on every render, because with no live games it polls on its
  idle back-off rather than the huge update_intervals.live the fixture relied
  on. The fixture now sets test_mode, so the live manager simulates its game
  and the run makes no requests. Rendered frames are unchanged.

## [1.37.1] - 2026-09-29

### Changed
- On a core that ships them, the favourite-team check and the timezone
  resolver run core's copies: `manager.py` imports `FavoriteTeamCheck` from
  `src.common.favorite_team_check`, and `hockey_timezone.py` resolves through
  `src.common.sports_timezone` with this plugin's values. Both core modules
  were promoted from this plugin's own `hockey_favorite_check.py` and
  `hockey_timezone.py`, which stay as the fallback on older cores (the floor
  stays 3.5.0).

No behaviour change: the timezone chosen and every log message are identical
on both paths, and every safety-harness render is byte-identical.

## [1.37.0] - 2026-09-28

### Changed
- Requires LEDMatrix core 3.5.0 (`ledmatrix_min_version` and
  `compatible_versions`), the first release that ships
  `src/common/espn_dates.py` and `src/common/sports_helpers.py`. The store
  refuses to install or update this version onto an older core.

### Removed
- `hockey_espn_dates.py`, the bundled copy of core's ESPN date-range helper.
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

## [1.36.1] - 2026-09-28

### Removed
- Deleted the bundled `base_odds_manager.py` fallback. It could never run:
  core has shipped `src.base_odds_manager` since v3.0.0, below this plugin's
  3.4.0 floor, so odds already came from core's `BaseOddsManager`. The
  import is now plain.
- Deleted the unused `MLBAPIDataSource` and `SoccerAPIDataSource`
  data source classes; nothing referenced them.

No behaviour change.

## [1.35.5] - 2026-09-28

### Changed
- Removed code that nothing called. No change in behaviour.

## [1.35.4] - 2026-09-28

### Fixed
- Each league's scroll settings apply to that league's scrolling strip: the
  scroll speed and dynamic duration came from the NHL settings whichever
  league was shown.

## [1.35.3] - 2026-09-28

### Fixed
- Scroll and Vegas cards follow each league's Display Options for records
  and rankings. They read only the shared defaults, so NCAA cards showed
  neither, whatever the league was set to; on Vegas the NCAA leagues' shots and
  power-play settings were not read either.

## [1.35.2] - 2026-09-28

### Fixed
- Upcoming games now stay up for the configured per-game time. SportsUpcoming
  set game_display_duration = 15, so every upcoming game got 15 s whatever the
  setting said; it now reads upcoming_game_duration, as football, baseball and
  ufc do. The adapter now forwards display_durations.recent and .upcoming to
  the managers as recent_game_duration / upcoming_game_duration; they were
  never passed, so Recent and Upcoming games also got 15 s each. Only boards
  with a non-default value change: the default is 15 s, the value the code
  used.
- The league's 'Enable dynamic duration' switch now works.
  supports_dynamic_duration returned the per-mode switch whenever it was
  present, and the core fills its default (off) into every config, so the
  league switch was never read. The league switch now turns dynamic duration
  on for every mode; a mode switch still turns on just that mode.

## [1.35.1] - 2026-09-28

### Changed
- Hides config controls that do nothing. defaults.update_interval_seconds and
  each league's update_intervals.base feed update_interval_seconds, which is
  never read: every manager replaces it with its own live, recent or upcoming
  interval. defaults.season_cache_duration_seconds and each league's
  display_durations.base have no reader. No behaviour change: the keys stay
  declared, so saved configs still load. README updated to match.

## [1.35.0] - 2026-09-25

### Changed
- **8 config control(s) that cannot affect anything are no longer drawn.**
  Each stays declared — `"x-display": "hidden"` — so a config already carrying
  it keeps validating and nothing is lost on upgrade; only the form control goes
  away.

  - `other_games_divisions` (×3) — the FBS / FCS / Other checkboxes. ESPN
    publishes those group rosters for **college football and nothing else**
    (`_DIVISION_GROUPS_BY_LEAGUE`), so here the lookup resolves nothing, the
    filter fails open, and no combination of boxes could change one game.
  - `other_games_min_quality` (×1) — "ranked" needs a poll. Without one the
    rank table stays empty and the check fails open, so the setting has
    exactly one meaningful value.
  - `display_options.show_ranking` (×1) — **worse than inert.** The rank table
    is always empty without a poll, and the badge *replaces* the record — so
    ticking it silently erased the records `show_records` was drawing.
  - `scroll_settings.scroll_delay` (×3) — its own description has read "Kept
    so saved configs still load; ignored" for releases, yet it was still an
    editable number. `scroll_speed` is the only pacing control.

  Left visible where the league genuinely publishes a poll: `ncaa_mens`,
  `ncaa_womens`.

### Fixed
- **The rankings fetch ran on leagues that publish no poll.**
  `_league_has_rankings` gated the quality-filter call site but not the
  `show_ranking` ones, so ticking Show Ranking on the NHL sent two requests an
  hour to endpoints that cannot answer. The gate moved to the top of
  `_fetch_team_rankings`, where it covers every caller and cannot drift apart
  again.

  Which leagues have a poll is **measured, not assumed** — ESPN's `/rankings`
  was probed for every scoreboard league on 2026-09-24. college-football (125
  teams), men's and women's college basketball (50 each), college hockey (4/5)
  and college lacrosse (28/33) answer 200 with real poll blocks; every
  professional league answers 404, and so does college baseball.

## [1.34.0] - 2026-09-25

### Added
- **Game-activity pop-ups for the NHL, off by default.** Turn on
  `nhl.display_options.show_game_activity` and the plays between goals pop
  up along the bottom of the live scorebug, then fade out. For example,
  `A. Matthews SHOT ON GOAL!  2nd 12:34`. This gives a scoreless game
  something to show. The name is white, what happened is in the acting
  team's colour, and the game clock is grey. Only on panels 64 rows or
  taller, where the bottom row can be spared.
- **New options under `customization.game_activity`:** `event_types`
  (`shots` and `penalties` by default; `hits`, `blocked_shots` and
  `missed_shots` can be added), `dwell_seconds`, `fade_seconds`,
  `use_team_colors`, and the `accent_color` / `text_color` / `time_color`
  pickers.

### Notes
- The plays come from the ESPN per-game summary that the goal-scorer card
  reads. It is polled off the render thread for the game on screen, once per
  live update. That is one extra request per live update, and only while the
  switch-mode live scorebug is on screen: none while another plugin is
  showing, in scroll mode, or on a panel under 64 rows. A pop-up can trail its
  play by up to that interval; its clock says when the play happened. The first poll of a game only notes
  where the feed is up to, so joining mid-period does not replay its shots.
- The text fades to black rather than cross-fading into the scorebug. A
  cross-fade shows the shot line through the pop-up.

## [1.33.2] - 2026-09-24

### Fixed
- **The goal-scorer card is drawn in the scoring team's colour.** The card
  read `home_team_color` / `away_team_color` off the game, but nothing in the
  hockey plugin ever set them, so on a real game `use_team_colors` had no
  effect: the banner, team row and headshot frame always fell back to the
  amber `accent_color`. The colours now come from ESPN's `team.color` /
  `team.alternateColor` on the scoreboard feed. They are clamped into the
  same brightness band baseball-scoreboard uses, so a navy is lifted and a
  white is toned down. A team whose primary is black, or has no hue, is
  drawn in its alternate colour rather than grey. A team with no usable
  colour keeps the configured `accent_color`.

## [1.33.0] - 2026-09-23

### Added
- **A goal-scorer card for the NHL, off by default.** Turn on
  `nhl.display_options.show_goal_scorer` and the celebration takeover gets a
  second beat: once it clears, the panel shows a card for the player who
  actually scored — headshot framed in the team colour, a `<TEAM> GOAL`
  banner carrying the period, clock and strength (PP/SH/EN), the scorer's
  name, number and position, their season line, the assists, and their age,
  height and hometown.

  The celebration could never say this on its own. It is armed from a **score
  delta** on the scoreboard feed, and that feed carries the score and never
  the scorer, so the card is a second request — made while the celebration is
  still on screen, so the answer is there by the time the card is due.
- **New options under `customization.goal_scorer`:** `dwell_seconds`,
  `show_headshot`, `show_stats`, `show_assists`, `show_bio_details`,
  `favorites_only`, `header_bar`, `use_team_colors`, `font` / `font_size`, and
  the `accent_color` / `text_color` / `stat_color` / `detail_color` pickers.
- **`fetch_game_summary` and `fetch_player_details` on the ESPN data source**,
  for the per-game plays and the scorer's bio. The bio is cached for a day,
  in memory and through the core cache.

### Notes
- **The card's font ladder includes the proportional Matrix faces.** The X11
  rungs alone made a poor ladder for a card this text-dense: `6x13`, `6x12`,
  `6x10` and `6x9` are all six pixels wide, so four consecutive steps get
  shorter and never narrower — which does nothing when the binding constraint
  is width, as it usually is here. `MatrixChunky8` is the same row height as
  `5x8` but proportional, drawing this card's text about a third narrower, and
  it separates `B` from `8` and `O` from `0` better than the `4x6` face whose
  confusion kept it off this ladder to begin with. Each Matrix face sits
  immediately before the X11 rung of its own height, so every choice is either
  unchanged or swapped for a same-height, narrower one: a 256×64 renders
  identically to before, while a 64×32 keeps `Jonny Brodzinski` where it used
  to truncate to `J. Brodzins`.
- **The card and the celebration are independent settings.** Either, both or
  neither: the card keeps its own per-game score baseline rather than reading
  the celebration's, because `SportsLive._check_for_goal` stops running when
  `celebration_enabled` is off — a card armed off `active_celebration` could
  never have appeared without the takeover. With both on the card waits for
  the takeover to clear; with the takeover off it appears as soon as the goal
  is seen. Its scope is its own too: `favorites_only` under
  `customization.goal_scorer`, not the celebration's
  `celebrate_opponent_goals`.
- **NHL only, and that is a data limit rather than a preference.** College
  hockey's ESPN summary carries no `plays` array at all, so there is no scorer
  to read. The gate is a league opting in via `espn_summary_sport_league`, not
  a league-name test, so college hockey simply never makes the request.
- Everything past the scorer's name degrades on its own. The goal play carries
  the scorer, the assists, the headshot and a season goal count, so the card
  is worth drawing before the bio lands; a field ESPN did not send is absent
  rather than drawn as an empty label. Rows are dropped least-important-first
  on panels too small to hold them all, rows built from several fields give up
  whole fields rather than being cut part-way through one (`Age 33`, not
  `Age 33  6' `), and a name too wide for the panel falls back to the short
  spelling ESPN also provides (`J. Brodzinski`) before anything is truncated.
- **The headshot cache is bounded from the start.** Each is cropped and
  downscaled to a 192px square — about 40 KB against the ~200 KB ESPN serves —
  and the directory is held to 200 files, least-recently-used evicted first.
  That ceiling is the one the baseball scoreboard had to learn the hard way
  (1.47.0); carrying it over rather than repeating the bug.
- The headshot loader is deliberately **not** named `logo_manager.py`.
  baseball-scoreboard already ships a module of that name and imports it from
  inside a method, and the core loads a plugin's top-level modules under their
  bare names — a second `logo_manager` is exactly the cross-plugin binding
  CLAUDE.md non-negotiable #4 exists to prevent.
- `ESPNDataSource.fetch_player_details` and `_parse_player_details` are
  recorded as intended divergences from the baseball lineage. Baseball needs a
  second `/overview` request because some of its athletes carry no season
  summary; NHL athletes always do, so hockey makes one request instead of two.
  `fetch_game_summary` is identical across both.

## [1.32.0] - 2026-09-20

### Added
- **A goal and win celebration takeover**, the same one football, soccer, AFL
  and NRL ship. When a favorite scores or wins a live game the scorebug gives
  way to a full-screen celebration for eight seconds: a gradient in the
  scoring team's colours, the goal net framing the score, the opposing crest
  dimmed so the team that scored reads at a glance, team-coloured confetti,
  and the scoring side's digits glowing. A win gets a sunburst instead of the
  net. Boston reads black and gold, Toronto blue, Vegas gold, Edmonton orange
  on navy.
- The colours come from the team's own crest rather than a colour table, so
  they cover every team ESPN names -- all three leagues, including the NCAA
  programmes no table would list. The crest's largest area becomes the dark
  backdrop and its most legible saturated colour becomes the banner, the
  digits and the confetti.
- Detection is built for hockey: a goal is a per-side increment, a goal waved
  off after review re-bases silently instead of re-firing, and a win only
  fires for a game this plugin watched go live, once, and never on the tie the
  feed briefly shows mid-shootout.
- Five new per-league settings: `celebration_enabled` (default `true`) plus
  the advanced `celebration_duration`, `celebrate_opponent_goals`,
  `celebration_team_colors` and `celebration_confetti`.
- The plugin now declares `needs_high_fps` while a celebration is on screen,
  so a goal that arrives while another plugin is showing gets a smooth
  celebration rather than one stepped once a second. Scrolling boards behave
  exactly as before.
- `test_goal_celebration.py`, covering detection, the palette, the scenery,
  the config path and the frame contract, with production-font goldens at
  128x32, 128x64 and 256x128. Its crests come from the core's committed
  assets/sports/nhl_logos, since this plugin deliberately bundles none.

## [1.31.1] - 2026-09-17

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

## [1.31.0] - 2026-09-16

### Added
- **Live games poll at the live interval.** The plugin implements
  `get_update_interval()`: while a game is in progress the core calls `update()`
  every `live_update_interval` seconds instead of at the static interval (the
  manifest's 60s, or `update_interval_seconds` where the manifest declares
  none). With nothing live it returns no opinion, so the idle cadence is
  unchanged. The Vegas cards and modes not on screen no longer lag behind the
  score.
- **Settings saved in the web UI apply without a restart.** `on_config_change`
  rebuilds the league managers, registry, scroll manager and rotation from the
  new config, so league enables, durations, live priority, display modes and
  favorites take effect immediately. A save that omits `enabled` keeps the
  current state.

### Changed
- **Requires LEDMatrix core 3.4.0**, the first release that consults
  `get_update_interval()` (ChuckBuilds/LEDMatrix#555).
- **`scroll_settings.scroll_delay` is documented as ignored.** It never affected
  scrolling (frames are paced to the panel refresh and `scroll_speed` sets the
  speed) but was described as a smoothness knob. The key stays declared so saved
  configs keep loading.

### Fixed
- **Switch-only installs no longer run the 125 FPS loop.** `enable_scrolling`
  was true whenever the scroll manager could be built, so the default all-switch
  config re-rendered a static scorebug every 8ms. The high-FPS loop is now
  requested only when a mode is actually set to scroll
  (`_has_any_scroll_mode()`, as football/afl/nrl/soccer do).
- **Scroll mode no longer freezes while a fetch runs.** The per-frame live
  refresh ran `manager.update()` on the render thread, so when a fetch was due
  the marquee stalled for the whole ESPN request. It is handed to a worker
  thread (one per manager at a time, at least 5s apart; the manager's own
  interval still decides whether anything is fetched).
- **Switch mode refreshes its managers off the render thread.** The draw-time
  refresh in `_try_manager_display()` ran inline, freezing the panel for each
  due fetch; it now uses the same worker dispatch as afl/nrl/soccer.

## [1.30.1] - 2026-09-16

### Fixed
- **Scores and schedules load again after ESPN stopped accepting date
  ranges.** Since 2026-09-15 ESPN answers `dates=YYYYMMDD-YYYYMMDD` scoreboard
  queries with `400 Bad Request` for every sport. Today's games, the
  lookback/lookahead window and the season schedule are all ranges, so the
  NHL and NCAA hockey boards logged `400 Client Error` and showed nothing. A rejected
  range is now fetched by `fetch_espn_scoreboard` (`hockey_espn_dates.py`, a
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

## [1.30.0] - 2026-09-15

### Added
- **`show_powerplay` draws a power-play marker (#431).** ESPN's
  `situation.isPowerPlay` was parsed into `power_play` and the setting was
  resolved into the manager config, but nothing drew either. A live card now
  shows a yellow `PP` centred between the clock and the score when those rows
  can hold it (every panel 48 rows or taller). On 32-row panels, which have no
  free row, the period/clock text is drawn yellow instead. The switch scorebug
  (`hockey.py`) and the scroll/Vegas card (`game_renderer.py`) share the rule,
  and the card resolves the setting through the same
  `display_options` → league → `defaults` ladder as shots on goal. With the
  setting off, or no power play, renders are unchanged.

### Documentation
- Removed the README's stale note that scroll and Vegas cards never show shots
  on goal; `game_renderer.py` already reads `show_shots_on_goal`.

## [1.29.1] - 2026-09-14

### Fixed
- **A null period no longer stops live games updating.** The live check that
  drops games which look finished compared `game.get("period", 0) >= 3`; that
  default only covers a missing key, so a scheduled or postponed game whose ESPN `status.period`
  was null raised `TypeError` (a `None` period text likewise raised
  `AttributeError`). `SportsLive.update()` does not catch it, so that league's
  whole live refresh was abandoned: live games already on the panel kept their
  last scores, new ones never appeared, and the error repeated on every poll
  while that game stayed in the feed.
  `update()` refreshes every league inside one `try`, so it also skipped that
  cycle's Recent/Upcoming refresh and every league after the failing one. A null or non-numeric period now
  counts as 0 and a null or non-string period text as empty; thresholds and
  clock handling are unchanged. ESPN normally sends an integer, so this takes a
  malformed feed.

## [1.29.0] - 2026-09-14

Drift fixes: behaviour sibling scoreboards already had, ported here.

### Added
- `scroll_card.switch_show_date` / `switch_show_time` (football #342). The
  full-screen upcoming scorebug read the scroll card's `show_date`/`show_time`,
  so hiding the date on the ticker also blanked it on the scoreboard.
- `update_intervals.live_odds` (default 60s). `update_intervals.odds` was
  declared but never forwarded to the managers; both now reach them.

### Fixed
- **Postponed, cancelled and suspended games no longer show on Recent as
  "Final 0-0".** ESPN files them under state `post`. A game is now final only
  when `status.type.completed` is set and the status is not
  postponed/canceled/suspended/delayed/abandoned.
- **A failed logo shows "Logo Error" instead of a black panel.** The text was
  drawn on a throwaway `.convert("RGB")` copy (three sites).
- **Full-screen odds no longer overprint the period and clock, "Final" or
  "Next Game".** An O/U with no favourite sits on the left instead of the
  centre, and the odds move down a row if they would still hit the top-centre
  text. A home spread of 0.0 is a pick'em, not a missing value, and a
  non-numeric top-level spread no longer raises.
- Upcoming now stops at `schedule_lookahead_days`. Selection read the
  season-wide cache, so it could show games weeks away (football #345).
- A mode that retakes the panel gives its current card a full dwell instead
  of skipping straight past it (football #345).
- Games rotated in between hourly updates now get odds (football #343).
- Vegas: the cards are rebuilt when scores or the slate change, not only when
  the cache is empty. Vegas reads only its own 'mixed' display and no longer
  takes over the standalone scroll. The per-frame "Returning N image(s)" log
  is now debug.
- A cached "no odds" marker is a cache hit, so ESPN is no longer asked again
  on every call.
- Scroll cards: with rankings and records both on, an unranked team now shows
  its record instead of nothing.
- Logos come from the core's `src.logo_downloader`. The bundled copy saved any
  HTTP 200 body as a PNG and wrote unmarked placeholders the refresh check
  could not recognise, so one failed download left a permanent grey box.
- Decoded logo caches are bounded LRU (core #559).
- `other_games_divisions` is passed through as-is: a hand-edited `"fcs"` string
  is no longer split into letters, and a null no longer breaks the adapter.
  `test_mode` now reaches the managers.
- A config `Infinity` in the schedule window or an integer setting no longer
  crashes manager construction.

### Removed
- `data_fetcher.py`, `debug_tb_games.py` and the test that covered only
  `data_fetcher.py`. Nothing at runtime imported them.
- The vendored `logo_downloader.py`.

### Changed
- Behaviour change: `scroll_card.show_date` / `show_time` no longer hide the
  date and time on the full-screen upcoming scorebug (they did since #336). A
  config that turned them off shows the date/time there again; turn off
  `switch_show_date` / `switch_show_time` to hide them.
- Behaviour change: Upcoming used to show the next games however far away
  they were. It now hides anything past `schedule_lookahead_days` (default 7),
  a favourite's game included, so in preseason or a long break the screen is
  empty until a game is inside the window. Raise the setting to see it sooner.
- The core floor stays at 3.3.0. `sports.py` imports `src.common.sports_shared`,
  which first shipped in core v3.3.1, but that release still reports
  `__version__ = "3.3.0"`, so a 3.3.1 floor would refuse every current core.

## [1.28.0] - 2026-09-14

### Added
- **Favorite games get extra turns in switch mode.** New game-limit setting
  `favorite_rotation_boost` (1-5, default 1): a favorite team's recent or
  upcoming card gets that many turns per rotation for every one turn other
  cards get, its extra turns spread evenly around the loop and kept apart
  whenever enough other cards remain to separate them. Previously only live
  games could weight favorites.

  Existing configs are unaffected: at the default of 1 every card is shown
  once per rotation, in the same order as before.

## [1.27.0] - 2026-09-11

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

## [1.26.1] - 2026-09-11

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

## [1.26.0] - 2026-09-10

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
  first and wrong for the second. Also fixes the rebuild-cost bookkeeping being
  keyed differently from where it is read, which left the duty-cycle cap inert
  in most plugins.
## [1.25.7] - 2026-09-11

### Fixed
- **Placeholder team logos draw their abbreviation at PressStart2P 16, not 12.**
  That face is crisp only at multiples of 8; 12 was anti-aliased, and 16 is the
  nearest crisp size for the 64px logo tile. Panel text was already on-grid via
  `_FONT_PIXEL_GRID` and is unchanged.

## [1.20.3] - 2026-09-01

### Fixed
- **Recent games now get their odds.** `SportsUpcoming` fetches odds for the games that survive selection and `SportsLive` fetches them per included game — the Recent screen never fetched them at all, so its "odds if available" renderer never had anything attached and every final rendered bare. `update()` now fetches odds for the selected finals, exactly as Upcoming does; ESPN keeps a completed game's closing line on the same endpoint, so a final is as answerable as an upcoming game. Same fix as football-scoreboard 2.29.3 — which only surfaced there because football's display-path rotation attached odds to rotated-in finals by accident; this plugin has no such rotation, so its finals were bare in every configuration. Pinned by `test_recent_games_get_odds.py`.
