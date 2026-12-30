# Baseball Scoreboard

Live, recent, and upcoming baseball on your LED matrix across three leagues —
**MLB**, **MiLB** (Minor League Baseball), and **NCAA Baseball**. The live
screen is a real scorebug: the score, the inning and whether it's the top or
bottom, the bases, the outs, and the count.

![A live MLB game on a 128x32 panel: San Diego 3, Cincinnati 4, top of the 4th,
bases empty, two out](../../docs/assets/baseball-scoreboard/hero.png)

*Every image in this README is real plugin output, rendered at the true panel
size from a recorded ESPN response and then scaled up so the pixels stay pixels.
The live shot is an actual game in progress on 2 September 2026 — the score,
inning, bases, outs and count are what the panel showed at that moment.*

---

## Table of Contents

1. [What's On Screen](#whats-on-screen)
2. [Quick Start](#quick-start)
3. [Installation](#installation)
4. [Three Leagues, Three Config Blocks](#three-leagues-three-config-blocks)
5. [How Games Are Picked](#how-games-are-picked)
6. [Configuration Reference](#configuration-reference)
   - [Plugin-wide settings](#plugin-wide-settings)
   - [Per-league: teams and filtering](#per-league-teams-and-filtering)
   - [Per-league: display modes](#per-league-display-modes)
   - [Per-league: how many games](#per-league-how-many-games)
   - [Per-league: durations](#per-league-durations)
   - [Per-league: update intervals](#per-league-update-intervals)
   - [Per-league: what appears on the card](#per-league-what-appears-on-the-card)
   - [Run and home-run celebrations](#run-and-home-run-celebrations)
   - [Game activity pop-ups](#game-activity-pop-ups)
   - [The extra baseball screens](#the-extra-baseball-screens)
   - [The matchup card: separator, date and time](#the-matchup-card-separator-date-and-time)
   - [Favourite team result colours](#favourite-team-result-colours)
   - [Seeing live games more often in the Vegas ticker](#seeing-live-games-more-often-in-the-vegas-ticker)
   - [Fonts, colours and offsets](#fonts-colours-and-offsets)
7. [Team Abbreviations](#team-abbreviations)
8. [Panel Sizes](#panel-sizes)
9. [Troubleshooting](#troubleshooting)
10. [Development](#development)
11. [Support](#support)

---

## What's On Screen

Each league contributes three display modes, so the plugin exposes nine in
total — `mlb_live`, `mlb_recent`, `mlb_upcoming`, `milb_live`, `milb_recent`,
`milb_upcoming`, `ncaa_baseball_live`, `ncaa_baseball_recent` and
`ncaa_baseball_upcoming`. Every one can be enabled or disabled independently,
via the `show_live` / `show_recent` / `show_upcoming` flags inside that
league's `display_modes` block.

![The three MLB display modes on a 128x32 panel: a live scorebug, a final
score, and an upcoming game with its first-pitch
time](../../docs/assets/baseball-scoreboard/display-modes.png)

| Mode | Shows | Centre of the card |
|------|-------|--------------------|
| `*_live` | Games in progress | Inning with a top/bottom arrow, the bases diamond, outs, and the count |
| `*_recent` | Completed games | `Final`, the score, and the date |
| `*_upcoming` | Scheduled games | `Next Game`, the date and first pitch in your timezone |

Reading the live scorebug, from the hero image above:

```text
        ▲4        top of the 4th (▼ for the bottom)
   ●   ◇          bases: filled = runner on. The diamond is
   ●  ◇ ◇         second at the top, third left, first right
   ◌             outs: filled = out recorded, hollow = still to come
       3-3        the count, balls-strikes
```

The away team is always on the left and the home team on the right.

---

## Quick Start

The minimum useful configuration is one league and your teams:

```json
{
  "baseball-scoreboard": {
    "enabled": true,
    "mlb": {
      "enabled": true,
      "favorite_teams": ["STL", "LAD"]
    },
    "milb": { "enabled": false },
    "ncaa_baseball": { "enabled": false }
  }
}
```

Turning off the leagues you don't follow matters more here than in a
single-league plugin: each enabled league fetches on its own schedule, and
NCAA Baseball in particular is out of season for most of the year, so leaving
it on costs requests for screens that will never have anything to show.

---

## Installation

**From the Plugin Store (recommended).** Open the LEDMatrix web interface at
`http://<your-pi-ip>:5000`, go to **Plugin Manager**, find **Baseball
Scoreboard** in the **Plugin Store** section, and click **Install**. Its own tab
appears in the second nav row for configuring leagues and favourite teams.

**Manually.** Copy this directory into your LEDMatrix `plugins_directory`
(default `plugin-repos/`) and restart the display service. The plugin's
metadata, including the nine display modes it registers, lives in
`manifest.json`.

---

## Three Leagues, Three Config Blocks

This is the biggest structural difference from the single-league scoreboards.
Almost every setting lives **inside a league block**, not at the top level:

```json
{
  "baseball-scoreboard": {
    "enabled": true,
    "timezone": "America/Chicago",

    "mlb":           { "enabled": true,  "favorite_teams": ["STL"] },
    "milb":          { "enabled": true,  "favorite_teams": ["MEM"] },
    "ncaa_baseball": { "enabled": false }
  }
}
```

Only nine settings are plugin-wide — see
[Plugin-wide settings](#plugin-wide-settings). Everything else
(`favorite_teams`, `display_modes`, durations, update intervals, filtering,
game limits, display options) exists **once per league** and is configured
independently. Setting `favorite_teams` at the top level does nothing.

The practical consequence: if you follow one MLB team and one MiLB affiliate,
you set two separate `favorite_teams` lists, and you can give them different
durations and different filtering.

---

## How Games Are Picked

Selection runs per league, per mode, on every update. Which of three code paths
runs depends on two settings in that league's block: whether `favorite_teams`
is empty, and whether `filtering.show_favorite_teams_only` is on.

**1. No favourites** (`favorite_teams: []`) — the next *N* games league-wide,
sorted by time.

**2. Favourites, exclusively** (`show_favorite_teams_only: true`) — only games
involving your teams, with a per-team budget: each favourite gets up to
`game_limits.upcoming_games_to_show` games, and a game between two favourites
counts toward both.

**3. Favourites first, then others** (`show_favorite_teams_only: false`) — your
favourites' games first, then a top-up of `game_limits.other_upcoming_games_to_show`
non-favourite games, with the combined list re-sorted by start time so the
cards still read as a schedule. The non-favourite games come from a window that
advances every `other_rotation_interval_seconds` (default 30 minutes), so the
board works through the day rather than resampling the same handful.

**What the numbers mean changes with the path.** This is the single most
confusing thing in the configuration:

| Selection path | `upcoming_games_to_show` means |
|----------------|-------------------------------|
| No favourites | A **total** across the league |
| Favourites, exclusively | A budget **per favourite team** |
| Favourites first, then others | A **total** for the favourites portion only |

Three favourite teams with a value of `3` is up to nine cards in the exclusive
path and three in the others.

**And it is a pool size, not a card count.** This catches people out: the panel
shows one game at a time and keeps its place between visits, cycling through
the pool. So raising `upcoming_games_to_show` gives you a *longer lap* — any
one game comes round **less** often, not more. If you want your team's next
game on screen more, make the number smaller, not bigger.

### Which non-favourite games fill the remaining slots

Two settings decide what qualifies, and both have important limits in baseball:

| Option | Values | Reality in this plugin |
|--------|--------|------------------------|
| `other_games_min_quality` | `ranked`, `any` | `ranked` needs a national poll, and **no baseball league has one** — NCAA Baseball included (`baseball/college-baseball/rankings` answers 404; measured 2026-09-24). It lets every game through, so it is **hidden from the form** in all three and no longer defaults to `ranked` anywhere |
| `other_games_divisions` | `[]` | Needs ESPN's FBS/FCS group rosters, which exist for **college football and nothing else**. Inert in every baseball league, so it is **hidden from the form** in all three. Still honoured if present in a saved config — which changes nothing, because no lookup is made |

**Your favourite teams are never filtered by either.** Follow a lower-division
side and its games always appear; these only decide what fills the *remaining*
slots.

Within the non-favourite pool the better matchup leads and each team appears
once: it is each team's *next* game, ordered by the best poll position of
either side, so a top-five matchup sits in the first window rather than
whichever starts soonest. Ties fall back to start time, and a league with no
poll stays chronological — which in this plugin means **every** league, since
ESPN publishes no `/rankings` for MLB, MiLB or college baseball. The ordering
code is shared with the scoreboards whose leagues do have a poll; here it is
always the chronological branch. Favourites are always ordered by when they
play; for your own team the next game is the point.

Both filters **fail open**. If the data behind them cannot be fetched the game
is allowed through, and if the filters between them leave nothing at all — your
teams idle and every other game rejected — the unfiltered list is used instead.
A board showing filler beats a board showing nothing. Setting
`other_upcoming_games_to_show` or `other_recent_games_to_show` to `0` is the
one way to ask for an empty slate, and that is honoured.

Two more rules that apply on top:

- `exclude_teams` beats everything — a team listed there is hidden from the
  live rotation and from finished scores even if it is also a favourite. That
  is what makes it useful for spoiler protection.
- If `show_favorite_teams_only` is `true` but `favorite_teams` is empty, the
  filter is skipped entirely and you get path 1. An empty favourites list never
  means "show nothing".

**Selection can only choose from games that were fetched.**
`schedule_lookback_days` (default `14`) and `schedule_lookahead_days`
(default `7`) bound the window. A fixture beyond the lookahead horizon cannot
appear no matter how high you set the limits.

### Live games

The live screen has its own selection. By default it shows only live games
involving your favourites; `filtering.show_all_live: true` includes every live
game. `filtering.favorite_live_boost` (default `2`) gives your team's game that
many turns per one turn for other live games, and queues it first when the
rotation refreshes. `live_priority` (default `true`) lets a live game
interrupt the normal mode rotation.

`stale_game_timeout` (default `300`) drops a live game that has gone that long
without an update, which is what stops a suspended or abandoned game holding a
slot forever.

---

## Configuration Reference

Options marked **advanced** are behind the "advanced" toggle in the web UI and
are safe to ignore.

### Plugin-wide settings

These nine sit at the top level, outside any league block.

| Option | Default | What it does |
|--------|---------|--------------|
| `enabled` | `true` | Whether the plugin takes part in the rotation at all |
| `display_duration` | `30` | Seconds each mode holds the panel before the rotation moves on |
| `game_display_duration` | `15` | Seconds each individual game shows before the next one within the same mode |
| `update_interval` | `3600` | **Hidden (still declared); has no effect.** The manifest's `update_interval` (60 s) wins in the core scheduler, and live games are polled at `live_update_interval`. |
| `timezone` | `""` | **Advanced.** IANA timezone for start times, e.g. `America/Chicago`. Blank follows the global LEDMatrix timezone, then the system one |
| `schedule_lookback_days` | `14` | **Advanced.** How far back the recent screens can see |
| `schedule_lookahead_days` | `7` | **Advanced.** How far ahead the upcoming screens can see |
| `no_data_interval_seconds` | `300` | **Advanced.** Gap between live checks when nothing is on, backing off the longer it stays quiet |
| `live_idle_max_interval_seconds` | `900` | **Advanced.** Ceiling for that back-off |

> **A leftover `"UTC"` from an older version?** This plugin used to persist
> `"timezone": "UTC"` into your saved config, where it then shadowed your real
> global timezone. That stale value is now detected and ignored automatically
> whenever your global or system timezone disagrees — no manual edit needed. If
> you genuinely want UTC here, set `Etc/UTC`, which is always honoured.

Baseball is a daily sport in season and dormant out of it, so the back-off pair
matters: out of season the plugin settles to one check every 15 minutes rather
than one every five.

### Per-league: teams and filtering

Set these inside `mlb`, `milb`, or `ncaa_baseball`.

| Option | Default | What it does |
|--------|---------|--------------|
| `enabled` | `true` for MLB, `false` for MiLB and NCAA | Whether this league is fetched and displayed at all |
| `favorite_teams` | `[]` | Team abbreviations, e.g. `["STL", "LAD"]` |
| `exclude_teams` | `[]` | Teams to always hide, from live *and* finished scores |
| `sport_ids` | all four | **MiLB only, advanced.** Which levels to fetch: `11` Triple-A, `12` Double-A, `13` High-A, `14` Single-A. Narrow it to the level your affiliate plays at; clearing every box falls back to all four rather than showing nothing |
| `filtering.show_favorite_teams_only` | `true` | Restrict to games involving `favorite_teams` |
| `filtering.show_all_live` | `false` | Show every live game, not just favourites' |
| `filtering.favorite_live_boost` | `2` | **Advanced.** Turns your favourite's live game gets per turn for others |

Abbreviations are ESPN's, not the club name — `STL`, `LAD`, `NYY`, `SD`, `CIN`.
If you are unsure of one, enable debug logging and the plugin logs
`home_abbr` and `away_abbr` for every game it processes.

### Per-league: display modes

| Option | Default | What it does |
|--------|---------|--------------|
| `display_modes.show_live` | `true` | Enable this league's live screen |
| `display_modes.show_recent` | `true` | Enable its recent screen |
| `display_modes.show_upcoming` | `true` | Enable its upcoming screen |
| `display_modes.live_display_mode` | `switch` | `switch` = one full-screen game at a time; `scroll` = all games scrolling sideways |
| `display_modes.recent_display_mode` | `switch` | As above, for recent |
| `display_modes.upcoming_display_mode` | `switch` | As above, for upcoming |

Every screenshot in this README is `switch` mode. `scroll` draws a compact card
per game and scrolls the strip, which fits more games on a long panel at the
cost of size; the `scroll_card` and `scroll_settings` groups only affect it.

### Per-league: how many games

| Option | Default | What it does |
|--------|---------|--------------|
| `game_limits.recent_games_to_show` | `5` | Finished games — see [what the numbers mean](#how-games-are-picked) |
| `game_limits.upcoming_games_to_show` | `1` | Scheduled games — same caveat |
| `game_limits.other_recent_games_to_show` | `5` | **Advanced.** Non-favourite finished games, in the favourites-first path |
| `game_limits.other_upcoming_games_to_show` | `1` | **Advanced.** Non-favourite scheduled games, same path |
| `game_limits.other_rotation_interval_seconds` | `1800` | **Advanced.** How often the non-favourite window advances |
| `game_limits.favorite_rotation_boost` | `1` | **Advanced.** Number of turns each favorite team's recent/upcoming game gets for every 1 turn other games get in switch mode. `1` shows each game once. |
| `game_limits.other_games_min_quality` | `any` | **Hidden.** Which non-favourite games earn a slot. No baseball league has a poll to rank against — ESPN publishes no `/rankings` for college baseball either — so `ranked` filters nothing |
| `game_limits.other_games_divisions` | `[]` | **Hidden.** Divisions non-favourite games may come from. A college football taxonomy, so it has no effect in any baseball league |

Note the asymmetric defaults: five recent games but one upcoming. That suits
baseball's daily schedule — yesterday produced a full slate of finals worth
rotating through, while "the next game" is usually the only upcoming one you
care about.

### Per-league: durations

| Option | Default | What it does |
|--------|---------|--------------|
| `live_game_duration` | `30` | Seconds per live game before rotating to the next |
| `non_favorite_live_game_duration` | `0` | **Advanced.** Separate, usually shorter duration for live games with no favourite in them. `0` means "use `live_game_duration` for everything" |
| `recent_game_duration` | `15` | **Advanced.** Seconds per finished game |
| `upcoming_game_duration` | `15` | **Advanced.** Seconds per scheduled game |
| `live_priority` | `true` | Let a live game in this league interrupt the normal rotation |
| `mode_durations.*` | `null` | **Advanced.** Fixed total duration for a whole mode, overriding the per-game maths |
| `dynamic_duration.enabled` | `false` | **Advanced.** Size a mode's duration from how many games it actually has |

Every league block carries the same two duration groups. `<league>` below stands
for `mlb`, `milb` or `ncaa_baseball`; the keys are the same in all three.

| Option | Default | What it does |
|--------|---------|--------------|
| `<league>.mode_durations.live_mode_duration` | `null` | **Advanced.** Fixed total seconds for the live mode. `null` uses the per-game maths. |
| `<league>.mode_durations.recent_mode_duration` | `null` | **Advanced.** The same for the recent mode. |
| `<league>.mode_durations.upcoming_mode_duration` | `null` | **Advanced.** The same for the upcoming mode. |
| `<league>.dynamic_duration.min_duration_seconds` | `30` | **Advanced.** Floor for a dynamically sized mode, so a single game still gets a reasonable turn. |
| `<league>.dynamic_duration.max_duration_seconds` | — | **Advanced.** Ceiling, so a full slate does not hold the board for minutes. |
| `<league>.dynamic_duration.modes.live.enabled` | `false` | **Advanced.** Per-mode override of `dynamic_duration.enabled`. |
| `<league>.dynamic_duration.modes.live.min_duration_seconds` | — | **Advanced.** Floor for that mode alone. |
| `<league>.dynamic_duration.modes.live.max_duration_seconds` | — | **Advanced.** Ceiling for that mode alone. |
| `<league>.dynamic_duration.modes.recent.enabled` | `false` | **Advanced.** |
| `<league>.dynamic_duration.modes.recent.min_duration_seconds` | — | **Advanced.** |
| `<league>.dynamic_duration.modes.recent.max_duration_seconds` | — | **Advanced.** |
| `<league>.dynamic_duration.modes.upcoming.enabled` | `false` | **Advanced.** |
| `<league>.dynamic_duration.modes.upcoming.min_duration_seconds` | — | **Advanced.** |
| `<league>.dynamic_duration.modes.upcoming.max_duration_seconds` | — | **Advanced.** |

`mode_durations` is read by the plugin itself (`_get_mode_duration` in
`manager.py`): a value set there replaces the per-game maths for that mode.

### Per-league: scroll tuning

Only used when a mode's `*_display_mode` is `scroll`. The same keys appear in all
three league blocks, and all are **Advanced**.

| Option | Default | What it does |
|--------|---------|--------------|
| `<league>.scroll_settings.scroll_speed` | `50.0` | Pixels per second. Higher scrolls faster. |
| `<league>.scroll_settings.scroll_delay` | `0.01` | **Hidden.** Ignored; kept declared so saved configs still load. Scrolling is paced to the panel refresh; `scroll_speed` sets the speed. |
| `<league>.scroll_settings.gap_between_games` | `48` | Pixels between game cards. |
| `<league>.scroll_settings.show_league_separators` | `true` | Draw a league icon between leagues in a mixed ticker. Only MLB has one: the core ships no MiLB or NCAA baseball icon, so those leagues scroll without one unless you add `assets/sports/milb_logos/MiLB.png` or `assets/sports/ncaa_logos/ncaa_baseball.png` to the LEDMatrix install. |
| `<league>.scroll_settings.dynamic_duration` | `true` | Size the mode's duration from how long the scroll actually takes, so a long slate is not cut off mid-scroll. |
| `<league>.scroll_settings.game_card_width` | `128` | Width of each card. Lower it on a multi-panel chain to fit more games on screen at once. |

`non_favorite_live_game_duration` is the setting for a full slate: with fifteen
games on at once, `live_game_duration: 30` and
`non_favorite_live_game_duration: 8` keeps your club's game on screen while the
rest still tick past.

It only takes effect when favourites are configured **and** non-favourite live
games are actually being shown — otherwise there is nothing on screen to
shorten:

| Favourites set? | Non-favourite games shown? | Game has a favourite? | Duration used |
|---|---|---|---|
| No | — | — | `live_game_duration` |
| Yes | No (`show_favorite_teams_only` on, `show_all_live` off) | yes | `live_game_duration` |
| Yes | Yes (`show_favorite_teams_only` off, or `show_all_live` on) | yes | `live_game_duration` |
| Yes | Yes | no | `non_favorite_live_game_duration`, when above `0` |

### Per-league: update intervals

All **advanced**. The defaults are tuned for a Raspberry Pi that is also driving
a panel.

| Option | Default | What it does |
|--------|---------|--------------|
| `live_update_interval` | `30` | How often live game data is refreshed |
| `recent_update_interval` | `3600` | How often the finished-games list is rebuilt |
| `upcoming_update_interval` | `3600` | How often the upcoming list is rebuilt |
| `update_interval_seconds` | `3600` | **Hidden (still declared); has no effect.** Every manager replaces it with its own live/recent/upcoming interval before anything reads it. |
| `stale_game_timeout` | `300` | How long a live game may go without an update before it is dropped |
| `odds_update_interval` | `3600` | How often betting odds are refreshed for recent and upcoming games |
| `live_odds_update_interval` | `60` | How often betting odds are refreshed for games in progress |
| `play_by_play_update_interval` | `20` | MLB and NCAA only. How often the live at-bat summary is refetched for the pitcher/batter, last-play and player-card screens |
| `player_bio_update_interval` | `300` | MLB and NCAA only. How often a player's bio and headshot are refetched for the card screens |

Background fetching itself (timeout, retries, queue priority) is fixed by the
plugin and has no per-league setting.

---

### Per-league: what appears on the card

| Option | Default | What it does |
|--------|---------|--------------|
| `display_options.show_records` | `false` | **Advanced.** Each team's win-loss record in the bottom corners |
| `display_options.show_odds` | `true` | Draw the betting line when ESPN has one |
| `display_options.show_ranking` | `false` | **Hidden.** Rank badge, in place of the record. No baseball league publishes a poll, so the badge was always empty — and because it *replaces* the record, turning it on erased the record `show_records` was drawing |
| `display_options.show_series_summary` | `false` | **Advanced.** Where the teams stand in the current series, on the finished-game scorebug. Shares the bottom row with the date and shortens ("Tied 1-1") to fit |
| `display_options.show_innings` | `true` | **Advanced.** The ▲/▼ inning at the top of the live scorebug (and the batting-half arrow on the traditional scoreboard). A finished game's `FINAL` always shows |
| `display_options.show_bases` | `true` | **Advanced.** The base-runner diamonds on the live scorebug |
| `display_options.show_outs` | `true` | **Advanced.** The outs dots on the live scorebug, and the `O` row of the traditional scoreboard's at-bat panel |
| `display_options.show_count` | `true` | **Advanced.** The balls-strikes count on the live scorebug, and the `B`/`S` rows of the traditional scoreboard's at-bat panel |

Turning one of the four live-scorebug elements off leaves a gap rather than
moving the others, so the layout you are used to stays put. NCAA Baseball's
feed carries no outs or count, so those two have nothing to hide there.

![The same finished game with show_records off and on; with it on, 69-70 and
82-56 appear in the bottom corners](../../docs/assets/baseball-scoreboard/show-records.png)

`show_odds` is not shown here because it cannot be captured in a still: odds
are fetched asynchronously on a background thread after the card is first
drawn, so the line appears a moment later, once the fetch returns. That also
means it costs an extra request per selected game — worth turning off if you
do not want the line.

### Run and home-run celebrations

When a team scores in a live game the plugin can take over the panel for a few
seconds, the way the hockey scoreboard does for a goal. It tells the two kinds
of score apart:

- **A run** shows a ball diamond in the scoring team's colours with a runner
  circling the bases, and reads `RUN SCORES!` or `<TEAM> SCORES!` (`<TEAM> +3!`
  when several came in at once).
- **A home run** shows the ball leaving the park over the outfield wall, with
  fireworks, and reads `HOME RUN!` or `<TEAM> HOMER!` -- `2-RUN HOMER!`,
  `3-RUN HOMER!` and `GRAND SLAM!` by how many it drove in. A bigger blast
  launches more fireworks.
- **A win** (a favourite's game going final) gets the sunburst and
  `<TEAM> WINS!`.

What makes it land: the score ticks up from the old total to the new one with
a floating `+1` (or `+4`), a glint sweeps across the headline, and a home run
opens with a bat-crack starburst and shakes the panel before it settles.

The score itself decides when to celebrate; ESPN's play-by-play decides which
kind. MiLB's feed carries no plays, so there every run is celebrated as a run.
If a summary has not caught up yet, the run is celebrated as a run rather than
guessed at.

The settings are per league (`mlb`, `milb`, `ncaa_baseball`):

| Setting | Default | What it does |
|---|---|---|
| `celebration_enabled` | `true` | Turn the takeover on or off |
| `celebration_duration` | `8` | **Advanced.** Seconds on screen (3-30) |
| `celebrate_opponent_runs` | `false` | **Advanced.** Also celebrate the opponent's runs, not just a favourite's. With no favourites set, every run in a shown game is celebrated |
| `celebration_home_runs_only` | `false` | **Advanced.** Only home runs (and wins) get the takeover; plain runs just update the scorebug |
| `celebration_team_colors` | `true` | **Advanced.** Draw it in the scoring team's colours, read from its logo; off uses a fixed navy and amber |
| `celebration_confetti` | `true` | **Advanced.** Team-coloured confetti, and the home-run fireworks and runner |

The runner, the fireworks and the tick-up move, so the plugin asks the core for
its high-frame-rate loop while a celebration is on screen. A celebration armed
while baseball is already showing steps at one frame a second for the rest of
that turn; every frame is a finished picture.

#### The scorer card

After a run, the plugin can show who drove it in, the way the hockey
scoreboard shows the goal scorer: a full-screen card with the batter's
headshot, a team-colour banner (`HOME RUN`, `2-RUN HOMER`, `GRAND SLAM`,
`RUN SCORES`), their name, number and position, their season line
(AVG/HR/RBI) and ESPN's own sentence for the play. For a run that came in on a
single or a walk, that sentence names the runner (for example "Turner singled
to center, Schwarber scored"). It follows the celebration as a second beat, or
appears straight away when the celebration is off -- the two are independent.
Rows are dropped least-important-first on small panels, and the wording
shortens (`PHI HR`, `Harper`) before it is cut off.

It is **off by default** and costs one extra ESPN request per run, plus one
for the batter's bio the first time that player is seen. It reads ESPN's
play-by-play, so it exists for MLB and NCAA Baseball only.

| Setting | Default | What it does |
|---|---|---|
| `display_options.show_scorer_card` | `false` | **Advanced.** Show the card after a run (MLB and NCAA Baseball) |
| `scorer_card_dwell_seconds` | `6` | **Advanced.** Seconds on screen (3-20) |
| `scorer_card_favorites_only` | `false` | **Advanced.** Only for a favourite team's runs |

### Game activity pop-ups

Between runs a scoreless inning can look frozen. With pop-ups on, a one-line
banner appears along the bottom of the live scorebug for the plays that happen
-- `Harper SINGLE!  Top 8th`, `Acuna Jr. STEALS 3RD  Bot 1st`,
`McFarlane IN RELIEF  Bot 7th` -- holds for a few seconds, then fades back to
the scorebug. It is the same idea as the hockey scoreboard's game-activity
banner. Runs are left to the celebration and the scorer card.

The banner picks the fullest wording that fits: a smaller font is tried before
any word is given up, then the surname alone, the short label (`1B`, `SB`,
`K`), the short inning (`T8`), and last of all the inning itself. Accents are
folded (`Acuna`), because the small face has no accented letters.

It is **off by default**, only draws on panels 32 pixels tall or more, and
reads ESPN's play-by-play, so it exists for MLB and NCAA Baseball only. It
costs one extra ESPN request per live update for the game on screen, shared
with the celebration when a run has just scored.

| Setting | Default | What it does |
|---|---|---|
| `display_options.show_game_activity` | `false` | **Advanced.** Show the pop-ups (MLB and NCAA Baseball) |
| `game_activity_detail` | `highlights` | **Advanced.** `hits_and_steals`: singles, doubles, triples, stolen bases. `highlights`: those plus strikeouts, walks, double plays, errors and pitching changes. `everything`: also outs and sacrifices |
| `game_activity_dwell_seconds` | `6` | **Advanced.** How long each pop-up stays, fade included (2-20) |
| `game_activity_fade_seconds` | `3` | **Advanced.** How much of that is spent fading out; `0` removes it at once (0-10) |

A pop-up can trail the play by up to one live update interval; the inning on it
says when it happened. A burst of plays keeps the newest three. The first look
at a game only records where the feed is, so joining a game mid-inning does not
replay its history.

### The extra baseball screens

Baseball has more to say than most sports mid-at-bat, so the plugin can
periodically take over with a dedicated screen. The Now Batting / Now
Pitching card is **on by default**; the rest are off. All of them cost an extra
per-game data fetch.

| Option | Default | What it does |
|--------|---------|--------------|
| `display_options.show_pitcher_batter` | `true` | A baseball card for the current batter and pitcher: headshot, name, team, number, position, season stats, age, hometown |
| `display_options.show_last_play` | `false` | Adds a short code for the last completed play (`1B`, `HR`, `K`, `BB`) to that screen |
| `display_options.show_player_card` | `false` | A separate card screen on its own slower rotation, for the batter only by default |
| `display_options.show_traditional_scoreboard` | `false` | A full-screen ballpark scoreboard: inning-by-inning line score, R/H/E, and an at-bat panel |

`show_last_play` only does anything with `show_pitcher_batter` on — it adds a
field to that screen rather than being a screen of its own.

**All four are MLB and NCAA Baseball only.** MiLB's data does not come from
ESPN in the same shape, so `milb.display_options` does not offer them. The pitcher/batter and player-card screens are
additionally **live-games only**, since the current at-bat is the data they are
built from; only the traditional scoreboard has a `game_scope` option, because
only it has anything to say about a finished game.

They also need panel height. The traditional scoreboard wants 64 rows or more
for a line score; both card screens hide the headshot on panels under 96 wide
or 32 tall and show whichever rows fit.

#### Traditional scoreboard: `customization.traditional_scoreboard`

A full-screen ballpark scoreboard — inning-by-inning line score with R/H/E, the
current inning highlighted, and a lit ball/strike/out column during a live
at-bat. It is not a display mode you select: it periodically *rotates into*
whichever game the normal rotation is already showing, then reverts.

| Option | Default | What it does |
|--------|---------|--------------|
| `game_scope` | `both` | `live`, `recent`, or `both`. `recent` is the "glance at the final line score" setting |
| `favorites_only` | `false` | Only rotate in for games involving this league's `favorite_teams`. Independent of the normal rotation's filtering, so you can watch every live game in the compact scorebug but reserve the full-screen treatment for your team |
| `dwell_seconds` | `6` | How long it stays each time it rotates in |
| `interval_seconds` | `30` | How often it rotates in |
| `font` | `9x15.bdf` | A fixed-size `.bdf` renders at its native pixel size with a smaller-sibling fallback; use a scalable `.ttf` (e.g. `press_start`) if you want `font_size` to control the size |
| `font_size` | `24` | Cap for scalable fonts only; ignored by `.bdf`. The screen auto-fits, so the default means "as big as the panel allows" |
| `use_team_colors` | `true` | Colour each abbreviation with the team's real ESPN colours instead of flat `text_color` |
| `show_team_color_backgrounds` | `true` | Tint each row with a ~12% wash of the team's colour plus an accent strip. Requires `use_team_colors` |
| `show_logos` | `true` | Small team logo beside each abbreviation when there is spare width |
| `show_dividers` | `true` | 1px grid lines between innings, rows and the R/H/E columns |
| `highlight_winner` | `true` | On a final game, colour the winner's run total in `winner_color`. Pairs with `game_scope: recent` |
| `text_color` | `[255, 255, 255]` | Score digits, and abbreviations when team colours are off |
| `header_color` | `[180, 180, 180]` | The inning-number and R/H/E header row |
| `highlight_color` | `[255, 140, 0]` | Current-inning highlight, the batting-team arrow, and lit ball/strike/out indicators |
| `divider_color` | `[90, 90, 90]` | The grid lines |
| `winner_color` | `[0, 200, 0]` | The winning team's run total on a final game |

```json
{
  "mlb": { "display_options": { "show_traditional_scoreboard": true } },
  "customization": {
    "traditional_scoreboard": { "game_scope": "recent", "favorites_only": true }
  }
}
```

#### Now batting / now pitching: `customization.at_bat_info`

A baseball card for whoever is at the plate and on the mound: their headshot
framed in the team colour, a `NOW BATTING` / `NOW PITCHING` banner, the
player's name, team, number and position, this season's stats, age and
bat/throw hand, hometown, and height/weight/seasons played.

```
┌────────────┬──────────────────────────────────┐
│            │ NOW BATTING  K                   │  ← banner, team colour
│   ┌────┐   │ Aaron Judge                      │
│   │face│   │ NYY #99 RF                       │
│   └────┘   │ AVG .241  HR 18  RBI 41          │
│            │ Age 34  B/T R/R                  │
│            │ Linden, CA                       │
└────────────┴──────────────────────────────────┘
```

With both players on, **each card gets its own `dwell_seconds`**, batter
first, so one rotation shows both cards rather than making the pitcher wait
for the screen to come round again — the screen stays up for twice as long.

There is no panel-size table behind this. The rows are priority-ordered and
the least useful are given up until what is left fits, so a 128×32 keeps the
banner, the name and a stat or two, a 128×64 adds the team and the trivia, and
a 256×64 carries the whole card. Rows made of several fields drop whole
trailing fields rather than being cut part-way through one — `Age 34`, not
`Age 34  B/T`. The headshot hides itself on panels under 96 wide or 32 tall.

**Card style needs the extra ESPN athlete lookup, and is MLB and NCAA Baseball
only.** On MiLB, on a brand-new at-bat, or for an athlete ESPN has no record
for, the screen falls back on its own to the original text layout — the
pitcher and batter labelled in full (`Pitcher: G. Cole` / `Batter: J. Soto`),
so there is no confusing the `B` with the balls indicator — rather than
drawing an empty card. Set `style` to `text` to pin it there always, which
also stops the athlete lookup the card needs.

| Option | Default | What it does |
|--------|---------|--------------|
| `style` | `card` | `card` for the full player card, `text` for the original two-line layout |
| `show_batter` | `true` | Card style. Include the current batter |
| `show_pitcher` | `true` | Card style. Include the current pitcher |
| `show_headshot` | `true` | Card style. The headshot, framed in the team's colour |
| `show_stats` | `true` | Card style. The season stat line |
| `show_bio_details` | `true` | Card style. Age/bat-throw, hometown, height/weight/seasons |
| `header_bar` | `true` | Card style. Banner knocked out of a solid team-colour bar (panels 48 rows and taller) |
| `favorites_only` | `false` | Only rotate in for favourites' games |
| `dwell_seconds` | `4` | Seconds each card stays (**Seconds Per Card** in the web UI) — the batter and pitcher each get this long |
| `interval_seconds` | `30` | How often it rotates in, counted from when the cards last appeared. 30 matches the default `live_game_duration`, so each live game gets one pass of the cards |
| `font` | `9x15.bdf` | As above |
| `font_size` | `24` | Cap for scalable fonts only |
| `use_team_colors` | `true` | Banner, name row and headshot frame in the team's colour — fielding team for the pitcher, batting team for the hitter |
| `pitcher_color` | `[255, 255, 255]` | Fallback when team colours are off |
| `batter_color` | `[255, 255, 0]` | Fallback when team colours are off |
| `text_color` | `[255, 255, 255]` | Card style. The player's name |
| `stat_color` | `[0, 220, 255]` | Card style. The season stat line |
| `detail_color` | `[170, 170, 170]` | Card style. The quieter trivia rows |
| `last_play_color` | `[0, 255, 255]` | Text style only. The last-play code line — always flat, since a play code belongs to no team. The card shows the code in the banner instead |

Headshots come from ESPN's athlete API and are cached in memory and on disk
under `assets/headshots/`, which is gitignored. They are only ever downloaded
in the background, never on the render path, so a player the plugin has not
seen before shows a text-only card for one rotation.

Each one is cropped and downscaled to a 192px square before it is written —
about 40 KB, against the ~200 KB full-size PNG ESPN serves — and the directory
is held to 200 files, least-recently-used evicted first. That caps the cache
at roughly **8 MB**, which matters on an SD card: MLB has ~1200 active players
and ESPN's NCAA baseball coverage is ten times that.

#### Player card

A second, slower card rotation for the current batter — and optionally the
pitcher — separate from the pitcher/batter screen above: headshot, jersey
number, position, bat/throw, and season stats. Turn it on if you want a card
on its own schedule; if you just want the at-bat to look like a baseball card,
`show_pitcher_batter` already does that.

Stats are ESPN's own per-position season pick — `AVG`/`HR`/`RBI`/`OPS` for a
hitter, `ERA`/`K`/`WHIP`/`SV` for a pitcher — trimmed from the right to
whatever the panel fits. Headshots come from ESPN's athlete API and are cached
in memory and on disk under `assets/headshots/`, which is gitignored. If a
headshot cannot be loaded the card renders text-only.

Under `customization.player_card`:

| Option | Default | What it does |
|--------|---------|--------------|
| `show_batter` | `true` | A card for the current batter |
| `show_pitcher` | `false` | Also a card for the pitcher. The batter wins when both are available |
| `favorites_only` | `false` | Only rotate in for favourites' games |
| `dwell_seconds` | `6` | How long the card stays |
| `interval_seconds` | `40` | How often it rotates in |
| `font` / `font_size` | `9x15.bdf` / `24` | As for the other screens; the cap applies to scalable fonts only |
| `use_team_colors` | `true` | The player's name in their team's ESPN colour |
| `use_team_colors_border` | `true` | The headshot frame in the team's colour |
| `border_color` | `[255, 200, 0]` | Frame colour when the team colour is off or unavailable |
| `text_color` | `[255, 255, 255]` | Name and the jersey/position/bat-throw line |
| `stat_color` | `[0, 220, 255]` | The season-stats line |

### The bases and outs indicators

A live card carries baseball's own furniture: a diamond of three bases and a
column of out circles. Both come from the feed and need no configuration, but
`customization.bases` and `customization.outs` restyle them.

![Default, recoloured and enlarged bases and outs](../../docs/assets/baseball-scoreboard/bases-and-outs.png)

| Option | Default | What it does |
|--------|---------|--------------|
| `customization.bases.diamond_size` | `7` | Size of each base diamond in pixels. |
| `customization.bases.occupied_color` | `[255, 255, 255]` | Fill colour when a base has a runner on it. |
| `customization.bases.empty_color` | `[255, 255, 255]` | Outline colour when a base is empty. |
| `customization.bases.x_offset` | `0` | Nudge the whole bases cluster horizontally; positive is right. |
| `customization.bases.y_offset` | `0` | Nudge it vertically; positive is down. |
| `customization.outs.circle_diameter` | `3` | Diameter of each out circle in pixels. |
| `customization.outs.counted_color` | `[255, 255, 255]` | Fill colour for outs already recorded. |
| `customization.outs.empty_color` | `[100, 100, 100]` | Outline colour for the outs still to come. |
| `customization.outs.spacing` | `2` | Vertical gap between the out circles. |
| `customization.outs.distance_from_bases` | `3` | Horizontal gap between the out column and the bases cluster. |

`occupied_color` and `empty_color` default to the same white, so a base reads as
occupied by being filled rather than by changing colour. Setting them apart — a
bright fill against a dim outline — makes the base state readable across a room.
The middle image above shows the outs recoloured and the empty bases dimmed; the
game behind it has nobody on base, so `occupied_color` has nothing to tint.

> **Enlarging these crowds a 32-pixel panel.** The third image uses
> `diamond_size: 9` and `circle_diameter: 4`, and the count below is pushed off
> the bottom. On a 32px-high panel the defaults are close to the practical
> maximum; there is room to grow on a 64px panel.

### The matchup card: separator, date and time

The **Matchup Card Layout** group (`scroll_card`, advanced) controls what sits
between the two logos before a game starts and how the date and time are
written. It applies to every display mode — the scroll ticker, the Vegas ticker
and the full-screen scoreboard.

| Key | Default | Values |
|-----|---------|--------|
| `vs_text` | `VS` | Any short string: `VS`, `@`, `at`, `v`. The away team is on the left, so `@` and `at` read as "away at home". Blank draws nothing |
| `upcoming_center` | `vs` | Scroll and Vegas cards: `vs`, `date_time`, `none` |
| `switch_upcoming_center` | `date_time` | The full-screen scoreboard: `date_time`, `vs`, `none`, `inherit` |
| `date_format` | `abbrev` | Scroll and Vegas: `abbrev` (Sep 19), `numeric` (9/19), `day_first` (19 Sep), `numeric_day_first` (19/9), `weekday` (Fri Sep 19) |
| `switch_date_format` | `numeric` | The same set for the full-screen scoreboard, plus `inherit` |
| `time_format` | `12h` | `12h` (7:40PM) or `24h` (19:40) |
| `show_date` / `show_time` | `true` | Drop either line **on an upcoming card** (scroll and Vegas only) |
| `switch_show_date` / `switch_show_time` | `true` | The same for the full-screen upcoming scoreboard. Separate switches because the originals predate that display reading this block, and sharing them would have changed what existing boards draw |
| `swap_date_time` | `false` | Swap the two lines. Each display starts from its own order, so this flips rather than forces: cards put the time on top, the full-screen stack puts the date on top |

The two `*_date_format` keys have different defaults on purpose: the cards have
always written `Sep 19` and the full-screen scoreboard `9/19`, so one shared
default would have restyled one of them.

#### When a finished game was played

The keys above describe an *upcoming* game. A **recent** game can show its date
too — useful once `schedule_lookback_days` is wide enough that "Final" might
mean last Tuesday.

| Key | Default | Values |
|-----|---------|--------|
| `recent_show_date` | `false` | Draw the date on the scroll and Vegas recent card, written in `date_format` |
| `recent_date_position` | `auto` | `auto`, `own_row`, `top_line` — see below |
| `switch_recent_show_date` | `true` | Draw it on the full-screen recent scoreboard, written in `switch_date_format` |

The full-screen scoreboard has always drawn this date; `switch_recent_show_date`
is the switch that turns it **off**. It used to be drawn raw, ignoring every
format setting — a panel set to `abbrev` showed `Sep 19` on its upcoming screen
and `9/19` here. It now follows `switch_date_format`, which defaults to
`numeric` and so renders identically until you change it.

The scroll and Vegas card is the new part here. Five of the eight sibling
scoreboards (AFL, basketball, football, NRL, soccer) already draw one on that
card, but their placement does not transfer: they centre the recent score and
leave the bottom edge free, while this card puts the score near the bottom. So
the date is off by default and the free strip is *above* the score:

- **`own_row`** — the clear strip between the FINAL line and the score. Needs
  a tall enough panel; on a short one, or with a large status font, there is
  no strip.
- **`top_line`** — in place of FINAL. No real loss on a card that is already
  showing a final score, and the only option that fits a 32px panel with a
  large status font.
- **`auto`** (default) — measures the fonts and panel in use and takes its own
  row where one fits, the top line where it does not. An explicit `own_row`
  with no room draws nothing rather than overprinting the score.

```json
{
  "scroll_card": {
    "recent_show_date": true,
    "recent_date_position": "auto",
    "date_format": "abbrev"
  }
}
```

Choosing the separator for the full-screen scoreboard moves the date and time
out of the middle and onto the top and bottom rows, and the "Next Game" header
gives up the top row to them. The `center_gap*` keys size the scroll and Vegas
card's middle strip only — the full-screen scoreboard pins its logos to the
panel edges and ignores them.

```json
{
  "scroll_card": {
    "vs_text": "@",
    "switch_upcoming_center": "vs",
    "date_format": "weekday"
  }
}
```

### Favourite team result colours

A run of games against the same opponent is hard to read at a glance: the same
two logos go past and only the digits change. Turn this on to colour a finished
game's score by how your team did — green for a win, red for a loss.

```json
{
  "customization": {
    "favorite_result_colors": {
      "enabled": true,
      "win_color": [0, 255, 0],
      "loss_color": [255, 0, 0],
      "tie_color": [255, 200, 0]
    }
  }
}
```

Off by default. Only *finished* games are coloured — live and upcoming cards are
untouched — and a game needs exactly one favourite in it: if neither side is a
favourite, or both are, the score keeps its normal colour. The three colours are
advanced settings; leave them alone for the defaults above.

### Seeing live games more often in the Vegas ticker

With Vegas scrolling on, live games stay in the ticker. How often they come round
is set in the **core** config, not in this plugin's settings. To have a live
game take over the display full screen instead, set `live_in_ticker` to `false`:

```json
{
  "display": {
    "vegas_scroll": {
      "live_in_ticker": true,
      "live_weight": 3,
      "favorite_live_weight": 5
    }
  }
}
```

The ticker is otherwise a strict round robin — every plugin appears once per
cycle — so with a dozen plugins a score comes round once a lap. `live_weight`
applies whenever this scoreboard has any live game; `favorite_live_weight`
applies when one of your teams is playing, a distinction that has to be made
here because the core can tell *that* a game is live but not *whose*.

The weight is per **plugin**, not per game: with fifteen games live this
scoreboard still occupies one slot at a time and picks between its own games
using `filtering.favorite_live_boost`. And more slots make the cycle *longer*,
not faster — everything else appears proportionally less often.

### Fonts, colours and offsets

`customization` restyles each text element independently, and is plugin-wide
rather than per-league. Each group takes `font`, `font_size` and `text_color`,
and the colour applies to the text drawn in that element's face on the
full-screen scoreboard and on the scroll and Vegas cards alike.

| Group | Covers |
|-------|--------|
| `score_text` | The score, and the matchup separator on an upcoming card |
| `period_text` | The clock, the inning, and the date and time on an upcoming scoreboard |
| `team_name` | Team names and abbreviations |
| `status_text` | Status lines such as "Next Game" |
| `detail_text` | Small detail lines |
| `rank_text` | Team rankings (unused here — no baseball league publishes a poll) |
| `odds_text` | The spread and over/under (4x6 at 6 by default, like `detail_text`) |

Colours are `[r, g, b]` or `"#RRGGBB"`, and every default is white except
`odds_text`, which defaults to the green the odds have always used (`[0, 255, 0]`):

```json
{
  "customization": {
    "score_text": { "font_size": 12, "text_color": [255, 220, 0] }
  }
}
```

`customization.layout` nudges individual elements by `x_offset` / `y_offset`
for panels where something sits slightly wrong. Its groups are `home_logo`,
`away_logo`, `score`, `date`, `time`, `status`, `record` and `odds`, each
defaulting to `0`/`0` (`ranking` is hidden and ignored: the rank badge sits in
the record slot). The record group takes two extra
keys, because the two records sit at opposite edges:

| Option | Default | What it does |
|--------|---------|--------------|
| `customization.layout.record.x_offset` | `0` | Ignored and hidden in the settings form; nothing reads it. Use the two keys below. |
| `customization.layout.record.y_offset` | `0` | Vertical nudge for both. |
| `customization.layout.record.away_x_offset` | `0` | Horizontal shift for the away record, drawn from the left edge. |
| `customization.layout.record.home_x_offset` | `0` | Horizontal shift for the home record, drawn from the right edge. |

The centre-gap settings size the strip kept clear down the middle of a scroll or
Vegas card, so the score is not drawn over the team logos. They do not affect the
full-screen scoreboard, which pins its logos to the panel edges.

| Option | Default | What it does |
|--------|---------|--------------|
| `scroll_card.center_gap` | unset | Pin the gap to an exact pixel width. Unset scales it with the card; `0` restores edge-to-edge logos. |
| `scroll_card.center_gap_ratio` | `0.28` | **Advanced.** Fraction of card width used when the gap is not pinned. |
| `scroll_card.center_gap_min` | `22` | **Advanced.** Floor in pixels for the scaled gap. |
| `scroll_card.center_gap_max` | `40` | **Advanced.** Ceiling in pixels for the scaled gap. |

---

## Team Abbreviations

`favorite_teams` and `exclude_teams` take ESPN's abbreviation, not the club
name. If you are unsure of one, enable debug logging — the plugin logs
`home_abbr` and `away_abbr` for every game it processes.

**MLB.** `ARI` `ATH` `ATL` `BAL` `BOS` `CHC` `CHW` `CIN` `CLE` `COL` `DET` `HOU`
`KC` `LAA` `LAD` `MIA` `MIL` `MIN` `NYM` `NYY` `PHI` `PIT` `SD` `SEA`
`SF` `STL` `TB` `TEX` `TOR` `WSH`

**NCAA Baseball.** `LSU` `FLA` `VAN` `ARK` `MISS` `TA&M` `TENN` `UK` `UGA`
`ALA` `AUB` `SC` `CLEM` `FSU` `MIA` `UNC` `DUKE` `WAKE` `VT` `LOU`, among
many others.

**MiLB.** Abbreviations vary by league and level (AAA, AA, A+, A) — for example
`DUR` (Durham Bulls), `SWB` (Scranton/Wilkes-Barre RailRiders), `MEM` (Memphis
Redbirds). The debug-log trick is the reliable way to find an affiliate's code.

---

## Panel Sizes

The scoreboard lays itself out from the panel dimensions rather than assuming a
size.

![The same live game rendered on 64x32, 128x32, 128x64 and 256x32
panels](../../docs/assets/baseball-scoreboard/panel-sizes.png)

- **64×32** is tight for baseball specifically: the bases diamond, outs and
  count all compete for the centre with the score. It works, but a wider panel
  is much easier to read across a room.
- **128×32** is the size everything is tuned for.
- **128×64** gives the scorebug room and is what the traditional scoreboard and
  player-card screens want.
- **256×32** keeps element sizes and centres them, so a long chain buys width
  rather than a bigger scoreboard — `scroll` mode is what makes a long panel
  pay off.

---

## Troubleshooting

**Nothing shows for a league I enabled.**
Check that league's `display_modes` — all three can be off. Then check whether
the league is in season: NCAA Baseball runs roughly February to June, and MiLB
finishes before MLB does.

**The upcoming screen is empty but I know there are games.**
`schedule_lookahead_days` defaults to `7`; during an All-Star break or between
series the next fixture can sit beyond it. The other common cause is
`show_favorite_teams_only: true` with favourites who are not playing.

**I see far more games than I asked for.**
`upcoming_games_to_show` is a *per-team* budget when `show_favorite_teams_only`
is on. See [How Games Are Picked](#how-games-are-picked).

**My settings seem to be ignored.**
Check they are inside the league block. `favorite_teams` at the top level does
nothing — it has to be `mlb.favorite_teams`. See
[Three Leagues, Three Config Blocks](#three-leagues-three-config-blocks).

**Start times are wrong by hours.**
Set `timezone`. ESPN reports first pitch in UTC and the plugin converts on
display.

**A team shows as a grey box instead of a logo.**
Logos are downloaded on demand and cached. A failed download used to be cached
permanently; on a current core it is retried automatically after six hours. If
you are on an older core, delete the undersized file (a real logo is tens of
kilobytes) and restart.

**The pitcher/batter or player-card screen never appears.**
Both need an extra per-game fetch and only appear during a live at-bat. They
also need panel height — check a 128×64 panel before concluding they are
broken.

---

## Development

### File structure

```text
baseball-scoreboard/
├── manifest.json                  # Metadata and version history
├── manager.py                     # BaseballScoreboardPlugin: league and mode routing
├── baseball_celebration.py        # Run / home-run / win celebrations
├── baseball_scorer_card.py        # The card naming who drove a run in
├── baseball_activity.py           # Play-by-play pop-up banners
├── mlb_managers.py                # MLB fetching and cache keys
├── milb_managers.py               # MiLB fetching
├── ncaa_baseball_managers.py      # NCAA fetching
├── sports.py                      # Shared sports engine: selection, extraction, rendering
├── logo_manager.py                # Logo loading and download
├── config_schema.json             # Settings schema; source of truth for defaults
└── test_*.py                      # Standalone regression tests
```

`sports.py` and the other shared files are **copies** carried by every sports
scoreboard in this monorepo. A fix in one must be ported to its siblings in the
same change — see
[docs/plugin-development/08-shared-sports-code.md](../../docs/plugin-development/08-shared-sports-code.md).

### Data source

ESPN's public scoreboard APIs for `baseball/mlb` and
`baseball/college-baseball`, and MLB's own API (`statsapi.mlb.com`) for MiLB. No
API key required.

One wrinkle worth knowing if you are testing: the recent and upcoming managers
read through the cache, but the live manager calls
`_fetch_todays_games()` straight over HTTP with no cache read. Seeded cache
fixtures therefore cannot drive the live screen.

### Regenerating the images in this README

```bash
python scripts/render_docs_assets.py --plugin baseball-scoreboard
```

The fixtures under `docs/assets/baseball-scoreboard/fixtures/` are real ESPN
responses captured on 2 September 2026. Because the live manager bypasses the
cache, its screen is fed by a **recorded HTTP response** rather than seeded
cache data — that is what `http_replay` in `shots.json` does. The result is
real data that re-renders identically every time, which
`--check` verifies.

---

## Support

- YouTube: <https://www.youtube.com/@ChuckBuilds>
- Instagram: <https://www.instagram.com/ChuckBuilds/>
- Discord: <https://discord.com/invite/uW36dVAtcT>
- Sponsor: [GitHub Sponsors](https://github.com/sponsors/ChuckBuilds) ·
  [Buy Me a Coffee](https://buymeacoffee.com/chuckbuilds) ·
  [Ko-fi](https://ko-fi.com/chuckbuilds/)

Released under the GNU General Public License v3.0 — see [LICENSE](LICENSE).
