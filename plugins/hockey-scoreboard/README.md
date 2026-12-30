### Connect with ChuckBuilds

- Show support on YouTube: https://www.youtube.com/@ChuckBuilds
- Stay in touch on Instagram: https://www.instagram.com/ChuckBuilds/
- Want to chat or need support? Reach out on the ChuckBuilds Discord: https://discord.com/invite/uW36dVAtcT
- Feeling generous? Support the project:
  - GitHub Sponsors: https://github.com/sponsors/ChuckBuilds
  - Buy Me a Coffee: https://buymeacoffee.com/chuckbuilds
  - Ko-fi: https://ko-fi.com/chuckbuilds/

---

# Hockey Scoreboard

Live, recent, and upcoming games across **NHL**, **NCAA Men's**, **NCAA
Women's**, **OHL**, **PWHL** and **World Juniors** hockey on your LEDMatrix
display — the first three from ESPN's public API, the OHL and PWHL from
HockeyTech's public feed and the World Juniors from the IIHF's (ESPN does not
carry them). No API key required.

![NHL live scorebug with shots on goal](../../docs/assets/hockey-scoreboard/hero.png)

## Contents

- [Quick start](#quick-start)
- [Display modes](#display-modes)
- [The leagues](#the-leagues)
- [OHL and PWHL](#ohl-and-pwhl)
- [World Juniors](#world-juniors)
- [Shots on goal](#shots-on-goal)
- [How games are chosen](#how-games-are-chosen)
- [Rotation, resume, and durations](#rotation-resume-and-durations)
- [Panel sizes](#panel-sizes)
- [Settings reference](#settings-reference)
- [Per-league settings](#per-league-settings)
- [Matchup separator and the upcoming card middle](#matchup-separator-and-the-upcoming-card-middle)
- [Fonts, colours and layout](#fonts-colours-and-layout)
- [Favorite team result colours](#favorite-team-result-colours)
- [Vegas ticker: seeing live games more often](#vegas-ticker-seeing-live-games-more-often)
- [Data source](#data-source)
- [Example configurations](#example-configurations)
- [Troubleshooting](#troubleshooting)

## Quick start

1. Install **Hockey Scoreboard** from the LEDMatrix Plugin Store.
2. Turn on `enabled`, then the leagues you want — `nhl` is on by default; both
   NCAA leagues, the OHL, the PWHL and the World Juniors are off.
3. Add your teams under each league's **Favorite Teams**.

```json
{
  "hockey-scoreboard": {
    "enabled": true,
    "nhl": {
      "enabled": true,
      "teams": {
        "favorite_teams": ["BOS", "TOR"],
        "favorite_teams_only": false
      },
      "filtering": {
        "recent_games_to_show": 3,
        "upcoming_games_to_show": 5
      },
      "live_priority": true
    },
    "ncaa_mens": {
      "enabled": true,
      "teams": { "favorite_teams": ["BU", "DEN"] }
    }
  }
}
```

## Display modes

Eighteen modes — three per league — that the LEDMatrix host rotation cycles
through independently.

![The three NHL display modes](../../docs/assets/hockey-scoreboard/display-modes.png)

| Mode | Shows | Top line |
|---|---|---|
| `nhl_live` | NHL games in progress | `P1`–`P3`, or `OT1` past the third |
| `nhl_recent` | Finished NHL games | `Final`, or `Final/OT` |
| `nhl_upcoming` | Scheduled NHL games | `Next Game`, then the date and puck drop |
| `ncaa_mens_live` / `_recent` / `_upcoming` | NCAA men's | As above |
| `ncaa_womens_live` / `_recent` / `_upcoming` | NCAA women's | As above |
| `ohl_live` / `_recent` / `_upcoming` | Ontario Hockey League | As above |
| `pwhl_live` / `_recent` / `_upcoming` | Professional Women's Hockey League | As above |
| `wjc_live` / `_recent` / `_upcoming` | IIHF World Junior Championship | As above |

The three period states:

![P2, Final and Final/OT](../../docs/assets/hockey-scoreboard/period-states.png)

Each mode renders as **switch** (one game at a time, timed) or **scroll** (all
games scroll horizontally at high FPS), set per league and per mode with
`<league>.display_modes.<mode>_display_mode`.

## The leagues

Each league has its own managers, its own favorites, and its own config block.
The two NCAA blocks are **identical to each other**, and the OHL and PWHL blocks
share their defaults (see [OHL and PWHL](#ohl-and-pwhl) for what those two
leagues cannot show); the NHL block differs in nine defaults, because an NHL
night is a smaller, faster-moving slate than a college one:

| Key | NHL | Both NCAA blocks |
|---|---|---|
| `<league>.enabled` | `true` | `false` |
| `<league>.display_durations.live` | `20` | `15` |
| `<league>.update_intervals.base` | `60` | `300` |
| `<league>.update_intervals.live` | `30` | `60` |
| `<league>.display_options.show_records` | `false` | `true` |
| `<league>.display_options.show_ranking` | `false` | `true`. **Hidden on the NHL since 1.35.0; still offered on the two NCAA leagues, which have polls.** |
| `<league>.display_options.show_shots_on_goal` | `true` | `false` |
| `<league>.display_options.show_powerplay` | `true` | `false` |

Everything else under [Per-league settings](#per-league-settings) is the same in
all six, with the prefix `nhl.`, `ncaa_mens.`, `ncaa_womens.`, `ohl.`, `pwhl.` or
`wjc.` (the World Juniors have the PWHL's defaults).

## OHL and PWHL

ESPN does not cover the Ontario Hockey League or the Professional Women's
Hockey League — its scoreboard answers HTTP 400 for both. Their games come from
**HockeyTech** (LeagueStat), the scorebar feed the leagues' own websites use,
reshaped into the same event format the ESPN leagues use. From there they
behave like any other league: switch and scroll modes, favorites, live
priority, goal and win celebrations, and the Vegas ticker.

| | NHL / NCAA | OHL / PWHL |
|---|---|---|
| Records | As ESPN reports them | `W-L-OTL`, overtime and shootout losses together |
| Period on Recent | `Final`, `Final/OT` | `Final`, `Final/OT` (a shootout counts as overtime) |
| Rankings, odds | NCAA ranking; odds where ESPN has them | **Not available** |
| Shots on goal, power play | From ESPN | **Not available** — the scorebar has neither |
| Goal scorer card, game activity | NHL only | **Not available** |

The settings that cannot do anything for these two leagues are hidden in the
web UI (still declared, so a saved config keeps validating). Favorite teams use
the league's own codes:

- **OHL**: `BAR`, `BFD`, `BRAM`, `ER`, `FLNT`, `GUE`, `KGN`, `KIT`, `LDN`, `NB`,
  `NIAG`, `OS`, `OSH`, `OTT`, `PBO`, `SAG`, `SAR`, `SBY`, `SOO`, `WSR`
- **PWHL** (2026–27), picked from a checklist: `BOS`, `DET`, `HAM`, `MIN`,
  `MTL`, `NY`, `OTT`, `SEA`, `SJ`, `TOR`, `VAN`, `VGS`. Las Vegas is `VEG` in
  the feed's preseason and `VGS` in the regular season; games and a favourite
  saved as `VEG` are both read as `VGS`.

PWHL crests ship with the plugin in `assets/pwhl_logos/`, trimmed to 128 px; wide
ones are padded top and bottom so they draw no wider than the rest on the full-screen
cards (scroll and Vegas cards trim the padding and fit each logo to its slot). A
club missing there, and every OHL club, is downloaded on first sight at full
size (the PWHL feed names a 50×50 thumbnail; logos are only ever scaled down).

Out of season the feed answers with the league's last and next games whatever
window is asked for; only games inside the schedule window are kept, so a May
final does not sit on the Recent screen all summer.

## World Juniors

The IIHF World Junior Championship (men's under-20) runs from December 26 to
early January. ESPN does not carry it, so games come from the feed behind
iihf.com's own game pages. Turn on `wjc.enabled` and, if you like, pick
favorites: `CAN`, `CZE`, `FIN`, `GER`, `LAT`, `NOR`, `SUI`, `SVK`, `SWE`, `USA`.
The rest of the year its screens have nothing to show and are skipped.

- **Clock.** The feed has no running clock, only the time of each play, so a live
  game shows its period and the time left at the latest shot, whistle or goal.
  It moves in jumps, and there is none in overtime. Intermissions read `INT 1`
  and `INT 2`. If the play-by-play cannot
  be read the top line says `Live`.
- **Scores** can trail the arena by about a minute: the feed is cached for
  around 30 seconds, on top of the live update interval.
- **Playoff games** appear once the IIHF has filled in both teams.
- **Records** are `W-L-OTL` in this tournament, overtime and shootout losses
  together.
- **Not available**: odds, rankings, shots on goal, power plays, the goal
  scorer card and game activity.

The feed is undocumented and the IIHF could change it. Each year's tournament
has its own id, listed in `WJC_TOURNAMENTS` in `data_sources.py` (2027 and 2028
so far); a later year needs a plugin update.

`<league>.hockeytech_key` (**Advanced**, string, default empty) overrides the
public feed key; leave it blank unless the league rotates its key.

## Shots on goal

`show_shots_on_goal` adds a shot line along the bottom of a live card. It is on
by default for the NHL, off for both NCAA leagues.

![shots on goal on and off](../../docs/assets/hockey-scoreboard/shots-on-goal.png)

Scroll and Vegas cards read the same setting, so the shot line appears there
too.

## Power play

`show_powerplay` marks a live game while ESPN reports a power play
(`situation.isPowerPlay`). It is on by default for the NHL, off for both NCAA
leagues, and applies to switch, scroll and Vegas cards alike.

- **Panels 48 rows or taller:** a yellow `PP` sits centred between the clock
  and the score.
- **32-row panels:** there is no free row for it, so the period and clock text
  turns yellow instead.

ESPN's flag does not say which team has the advantage, so the marker is
centred rather than placed on a team's side. It disappears when the power play
ends.

## How games are chosen

**`upcoming_games_to_show` is not "how many cards you see".** It is the size of
a *pool*. The panel cycles through that pool one card at a time and keeps its
place between visits, so a pool of 3 means the board rotates through the same 3
games until the schedule moves on. A bigger number gives you a *longer lap*, so
any one game comes round **less** often.

Which regime you are in depends on that league's `teams.favorite_teams` and
`teams.favorite_teams_only`:

| `favorite_teams` | `favorite_teams_only` | What you get |
|---|---|---|
| empty | either | The next N games league-wide, chronologically. Every game is a non-favorite game, so the `other_*` filters apply to all of them. |
| set | **on** | Only your teams. The limit is a budget **per team**. |
| set | **off** (default) | **Your teams first, then other games to fill.** Both limits are **totals**. |

Note the key is `teams.favorite_teams_only`, not `show_favorite_teams_only` as
in the single-league scoreboards, and it defaults to **off** here.

### The selection settings

Per league, under `filtering`, all **Advanced**:

| Option | Default | Description |
|---|---|---|
| `recent_games_to_show` | `5` | Pool size for finished games. |
| `upcoming_games_to_show` | `10` | The same for scheduled games. |
| `other_recent_games_to_show` | `5` | How many **non-favorite** finished games to add. `0` gives favorites only. |
| `other_upcoming_games_to_show` | `10` | The same for scheduled games. |
| `other_rotation_interval_seconds` | `1800` | How often the non-favorite slice advances. `0` pins it. |
| `favorite_rotation_boost` | `1` | Number of turns each favorite team's recent/upcoming game gets for every 1 turn other games get in switch mode. `1` shows each game once. |
| `other_games_min_quality` | `ranked` | Which non-favorite games qualify: `any` or `ranked`. **Hidden on the NHL since 1.35.0; still offered on the two NCAA leagues, which have polls.** |
| `other_games_divisions` | `["fbs"]` | Which divisions non-favorite games may come from. **Hidden from the config form since 1.35.0 — no hockey league has FBS/FCS rosters.** |

**Your favorite teams are never filtered by the last two.** Those settings only
decide what fills the *remaining* slots.

> **Both are effectively inert in hockey.** `ranked` needs a national poll and
> the division filter needs ESPN's FBS/FCS group rosters, which are a college
> *football* taxonomy — no lookup is even attempted here, so every game passes
> both and neither costs a request.

### Variety comes from turnover

Rather than widening the pool, the non-favorite slice **moves**: the window
advances by its own width every `other_rotation_interval_seconds`, so
consecutive windows do not overlap and the board works through the schedule
instead of resampling the front of it. Your favorites are not rotated — for
upcoming games the soonest ones are the point.

Both filters **fail open**: if the data behind them cannot be fetched, the game
is allowed through. They fail open a second time as a set — if the filters
between them leave nothing at all, the unfiltered list is used instead. Setting
`other_upcoming_games_to_show` or `other_recent_games_to_show` to `0` is the one
way to ask for an empty slate, and that is honoured.

### Live rotation

When several games are live at once the rotation is weighted: a game involving
one of your teams gets `teams.favorite_live_boost` turns for every one turn
other live games get, and is queued first whenever the rotation refreshes. It
never interrupts a game already on screen — it just gets more and sooner turns.
Set it to `1` for even rotation. It is independent of `live_priority`, which
controls whether live games preempt the recent/upcoming rotation at all.

A live game the API stops reporting for `update_intervals.stale_game_timeout`
seconds is dropped, so an abandoned game does not sit on the board forever.

### Shorter dwell for non-favorite live games

`display_durations.non_favorite_live` (0–120, default `0` = off) gives live
games involving **none** of your teams a shorter turn. It only takes effect when
favorite teams are configured **and** non-favorite live games are being shown —
`favorite_teams_only` off, or `show_all_live` on:

| Favorites set? | Non-favorite games shown? | Game has a favorite? | Duration used |
|---|---|---|---|
| No | — | — | `display_durations.live` |
| Yes | No | favorite | `display_durations.live` |
| Yes | Yes | favorite | `display_durations.live` |
| Yes | Yes | none | `display_durations.non_favorite_live`, when above `0` |

### Excluding teams

`teams.exclude_teams` hides teams from **both** the live rotation and the
recent/final scores — useful when you plan to watch a game delayed. It uses the
same abbreviations as `favorite_teams` and always wins when a team appears in
both lists.

## Rotation, resume, and durations

The plugin registers its eighteen modes in `manifest.json`, and the display
controller rotates through them in the order they appear:
`nhl_recent`, `nhl_upcoming`, `nhl_live`, then the same three for
`ncaa_mens`, then `ncaa_womens`, `ohl`, `pwhl` and `wjc`. Reorder them in
`manifest.json` to change the sequence.

A league or mode disabled in the config makes the plugin return `False` for that
mode and the controller skips it, so you can disable a whole league or a single
mode within one and the rotation closes up around it.

### Resume

When a mode's time runs out before it has shown every game in its pool, it
**resumes where it left off** on the next visit rather than restarting:

```text
Cycle 1: Recent mode (60s, 10 games in the pool)
  games 1-4 shown, time expires, rotate

Cycle 2: Recent mode resumes
  games 5-8 shown, time expires, rotate

Cycle 3: Recent mode resumes
  games 9-10 shown, full lap complete, progress resets
```

### Dynamic duration

With no per-mode duration configured, the mode's total is calculated as
`number_of_games x per_game_duration` — 24 games at 15s each is a 360-second
mode. That shows everything but can make a mode very long on a full slate, which
is what `dynamic_duration.max_duration_seconds` is for.

## Panel sizes

![Live card at four panel sizes](../../docs/assets/hockey-scoreboard/panel-sizes.png)

The plugin passes the render-safety harness with no failures. At 64x32 the two
crests and the centre column share very little room; 128x32 or wider is a much
better fit, especially with the shot line enabled.

## Settings reference

Settings marked **Advanced** sit behind the *Advanced* toggle in the web UI.
Defaults are the schema defaults, which is what the web UI writes.

### Plugin level

| Key | Type | Default | What it does |
|---|---|---|---|
| `enabled` | boolean | `false` | Master on/off switch for the whole plugin. |
| `timezone` | string | `""` | **Advanced.** IANA zone for start times, e.g. `America/Chicago`. Blank follows the LEDMatrix global timezone, then the host system's, then UTC. |
| `schedule_lookback_days` | 1–60 | `14` | **Advanced.** How far back to fetch for the Recent screens. |
| `schedule_lookahead_days` | 1–60 | `7` | **Advanced.** How far ahead to fetch for Upcoming. A game beyond this horizon is never fetched. |
| `no_data_interval_seconds` | 5–86400 s | `300` | **Advanced.** Wait between live checks when nothing is live. Backs off further the longer nothing is found. |
| `live_idle_max_interval_seconds` | 5–86400 s | `900` | **Advanced.** Ceiling for that back-off. Useful out of season. |

### Defaults

Fallbacks used when the corresponding per-league setting is absent.

| Key | Type | Default | What it does |
|---|---|---|---|
| `defaults.display_duration` | 5–60 s | `15` | Per-game on-screen time. |
| `defaults.show_records` | boolean | `false` | Draw win-loss records. |
| `defaults.show_ranking` | boolean | `false` | **Advanced.** Draw poll rank badges. **Hidden on the NHL since 1.35.0; still offered on the two NCAA leagues, which have polls.** |
| `defaults.show_odds` | boolean | `false` | **Advanced.** Draw betting odds. |
| `defaults.show_shots_on_goal` | boolean | `false` | Draw the shot line on live cards. |
| `defaults.show_powerplay` | boolean | `true` | Mark live games during a power play — see [Power play](#power-play). |
| `defaults.update_interval_seconds` | 30–86400 s | `3600` | **Hidden (still declared); has no effect.** Every manager replaces it with its own live/recent/upcoming interval before anything reads it. |
| `defaults.season_cache_duration_seconds` | 3600–604800 s | `86400` | **Hidden (still declared); has no effect.** Nothing reads it. |

> **The per-league copy wins, and several of its defaults are different.** Each
> league's `display_options.*` overrides the matching `defaults.*`. Because the
> web UI writes schema defaults on save, a saved config already carries the
> per-league value, and changing the `defaults` copy then appears to do nothing.
> Change the per-league setting. The clearest case is
> `show_shots_on_goal`: `false` under `defaults`, `true` under `nhl`.

## Per-league settings

Every table below exists six times — under `nhl`, `ncaa_mens`,
`ncaa_womens`, `ohl`, `pwhl` and `wjc` — with the same keys (the last three's defaults
are the NCAA ones). `<league>` stands for any of them; where the
NHL default differs, both are given as *NHL / NCAA*.

### Enable and priority

| Key | Type | Default | What it does |
|---|---|---|---|
| `<league>.enabled` | boolean | `true` / `false` | Build this league's managers at all. |
| `<league>.live_priority` | boolean | `true` | Let this league's live games interrupt the rotation and display immediately. |

### Goal and win celebrations

When a favorite team scores or wins a **live** game, the scorebug briefly
gives way to a full-screen celebration drawn in the **scoring team's own
colours**, read from that team's crest: a team-coloured gradient behind the
screen, the goal net framing the score, the opposing crest dimmed so the team
that scored reads at a glance, confetti in the team's colours, and the scoring
side's digits glowing. A winner gets a sunburst behind the banner instead of
the net.

| Key | Type | Default | What it does |
|---|---|---|---|
| `<league>.celebration_enabled` | boolean | `true` | Show the takeover when a favorite scores or wins a live game. |
| `<league>.celebration_duration` | 3-30 s | `8` | **Advanced.** How long it holds the panel. |
| `<league>.celebrate_opponent_goals` | boolean | `false` | **Advanced.** Also celebrate the opponent's goals. |
| `<league>.celebration_team_colors` | boolean | `true` | **Advanced.** Draw it in the scoring team's colours. Off uses a fixed navy and amber. |
| `<league>.celebration_confetti` | boolean | `true` | **Advanced.** Fall team-coloured confetti across the screen. |
| `<league>.celebration_goal_light` | boolean | `false` | **Advanced.** Add a flashing goal light to the goal takeover — see [Goal light](#goal-light). Goals only; needs a panel at least 256 wide and 48 tall. |

### Goal light

With `celebration_goal_light` on, a goal takeover gets a pixel-art rink beacon in the scoring team's colour, beside that team's crest: a bell-shaped lens on a bolted base, its reflector streak sweeping across the glass while striped beams fan out either side and trade left and right, the lens going dark between flashes. It is drawn with a stepped drop shadow, dim scanlines on the beams and plus-shaped twinkles, in the same pixel-art style as Fantasy Blitz and blackjack. A home goal puts it on the right, mirrored.

It needs a panel at least 256 pixels wide and 48 tall; smaller panels draw the plain celebration. Win takeovers are unchanged. The plugin already asks the core for the high-frame-rate loop while a celebration is on screen, so the lamp animates smoothly; on a board that still samples once a second each frame is a finished picture.

A goal that is later waved off re-bases silently rather than celebrating
again, and a win only fires for a game this plugin actually watched go live,
so a board started after the final horn stays quiet.

Every frame is a finished screen rather than a step of an animation, because
unless a league is in `scroll` mode the core redraws this plugin about once a
second and any single frame may be the only one anyone sees. When a goal
arrives while another plugin is on screen the plugin asks the core for its
high-FPS loop, and the confetti and the glow run smoothly.

### Goal scorer card

**Off by default, NHL only.** Turn on `nhl.display_options.show_goal_scorer`
and the celebration gets a second beat: once the takeover clears, the panel
shows a card for the player who actually scored.

```
┌──────────┬────────────────────────────────┐
│          │ WSH GOAL   3rd 9:45   SH       │  ← banner, team colour
│  ┌────┐  │ Jonny Brodzinski               │
│  │face│  │ #76 C                          │
│  └────┘  │ G 6  A 10  PTS 16  +/- -1      │
│          │ A: M. Fehervary  T. Niederbach │
│          │ Age 33  6' 0"  211 lbs         │
└──────────┴────────────────────────────────┘
```

**The card and the celebration are independent settings.** You can have the
card without the takeover, the takeover without the card, both, or neither.
With both on the card is the second beat, waiting for the takeover to clear;
with the takeover off the card appears as soon as the goal is seen. The card
keeps its own score baseline for exactly this reason — the celebration's
detection stops running when `celebration_enabled` is off, so a card riding on
it could never appear alone.

What neither can get from the scoreboard feed is *who* scored — that feed
carries the score and nothing else — so the card is a second ESPN request,
fired the moment the goal is spotted.

Everything past the name is optional and degrades on its own. The goal play
itself carries the scorer, the assists, the headshot and a season goal count,
so a card is worth drawing before the bio lookup lands; the bio then fills in
the number, position, full season line, age, height and hometown. Rows are
dropped least-important-first on panels that cannot hold them all — a 128×32
keeps the banner, the name and a stat or two — and a row built from several
fields gives up whole fields rather than being cut part-way through one. A
name too wide for the panel falls back to the short spelling ESPN also
provides (`J. Brodzinski`) before anything is truncated.

**NHL only** is a data limit, not a preference: college hockey's ESPN summary
carries no play data at all, so there is no scorer to read.

Cost is one extra ESPN request per goal for the play, plus one for the
scorer's bio the first time that player is seen — bios are cached for a day.
Headshots are cached in memory and on disk under `assets/headshots/`, which is
gitignored; each is cropped and downscaled to a 192px square (~40 KB against
the ~200 KB ESPN serves) and the directory is held to 200 files,
least-recently-used evicted first, so the cache cannot grow without bound on
an SD card. They are only ever downloaded in the background, never on the
render path.

Under `customization.goal_scorer`:

| Key | Type | Default | What it does |
|---|---|---|---|
| `dwell_seconds` | 2-20 s | `6` | How long the card holds the panel. With the celebration also on it waits for the takeover first, so the combined interruption is `celebration_duration` plus this. |
| `favorites_only` | boolean | `false` | Only for goals by one of this league's `favorite_teams`. The card's own scope — not tied to the celebration's `celebrate_opponent_goals`. |
| `show_headshot` | boolean | `true` | The scorer's headshot, framed in the team's colour. Hidden under 96×32. |
| `show_stats` | boolean | `true` | The season line (G/A/PTS/+−). |
| `show_assists` | boolean | `true` | The assists row. |
| `show_bio_details` | boolean | `true` | Age, height and weight, hometown. |
| `header_bar` | boolean | `true` | Banner knocked out of a solid team-colour bar (panels 48 rows and taller). |
| `use_team_colors` | boolean | `true` | Banner, number/position row and headshot frame in the scoring team's colour. |
| `font` / `font_size` | string / 6-24 | `9x15.bdf` / `24` | The card auto-fits, stepping down a ladder that includes the proportional `MatrixChunky8` and `MatrixLight6` faces — they fit about a third more text per row at the same height, which is what keeps a full name on a 64×32. The cap applies to scalable fonts only. |
| `accent_color` | RGB | `[255, 200, 0]` | Banner and frame when team colours are off or unavailable. |
| `text_color` | RGB | `[255, 255, 255]` | The scorer's name and the assists row. |
| `stat_color` | RGB | `[0, 220, 255]` | The season stat line. |
| `detail_color` | RGB | `[170, 170, 170]` | The quieter trivia rows. |

### Game activity pop-ups

**Off by default, NHL only, panels 32 rows or taller.** Turn on
`nhl.display_options.show_game_activity` and the plays between goals pop up
along the bottom of the live scorebug, so a scoreless game still shows the
action:

```
┌────────────────────────────────────────┐
│               P2 12:34                 │
│  TOR          0-0           BOS        │
│                                        │
│ A. Matthews SHOT ON GOAL!  2nd 12:34   │  ← pop-up, then fades out
└────────────────────────────────────────┘
```

The player's name is white, what happened is in the acting team's colour, and
the period and game clock are grey. Each pop-up holds, then its text dims to
black and the scorebug's own bottom row (the shot line or records) comes back.
A switch-mode board is redrawn once a second, so the fade steps down once a
second. It is a ramp rather than a blink.

The line fits itself to the panel. It keeps the full wording and steps down
the font first. Then it gives up, in order, the initial (`A. Matthews` →
`Matthews`), the long label (`SHOT ON GOAL!` → `SHOT!`), the period ordinal,
and last of all the clock. A 256-wide panel shows the whole line, a 128×64
shows `Matthews SHOT ON GOAL!  2nd 12:34`, and a 64×64 is left with
`Matthews SHOT!`. A 128×32 shows the whole line too; a 96×48 drops the long
label and a 64×32 also drops the clock. The banner takes the shot line's row,
which on a 32-row panel sits below the score, so the score is never covered.
Panels under 32 rows are never drawn on: there is no row below the score.

Goals are left to the [celebration](#goal-and-win-celebrations) and the
[goal scorer card](#goal-scorer-card), which take the whole panel.

**Where the plays come from.** The scoreboard feed has no play-by-play, so this
reads the same per-game ESPN summary the goal card uses. It is polled for the
game on screen, once per live update (`update_intervals.live`, 30 s by
default for the NHL). That costs one extra ESPN request per live update, and
only while the live scorebug is on screen. Polling stops while another plugin
is showing, in `scroll` mode (the scroll and Vegas cards have no pop-ups), and
on panels under 32 rows. It also means a pop-up can trail the play by up to that
interval, and the clock on it says when the play happened. The first poll of a
game only notes where the feed is up to, so joining a game mid-period does not
replay every shot it has had. A burst of plays keeps the newest three.
**NHL only** for the same reason as the goal card: college hockey's summary
carries no play data.

Under `customization.game_activity`:

| Key | Type | Default | What it does |
|---|---|---|---|
| `event_types` | list | `["shots", "penalties"]` | Which plays pop up: any of `shots` (on goal), `penalties`, `hits`, `blocked_shots`, `missed_shots`. The last three are far more frequent and will crowd out the rest. |
| `dwell_seconds` | 2-20 s | `6` | How long each pop-up stays, including its fade. |
| `fade_seconds` | 0-10 s | `3` | How much of that it spends fading out. `0` disappears at once. |
| `use_team_colors` | boolean | `true` | What happened (`SHOT ON GOAL!`, `PENALTY`, …) in the acting team's colour. |
| `accent_color` | RGB | `[255, 200, 0]` | What happened, when team colours are off or unavailable. |
| `text_color` | RGB | `[255, 255, 255]` | The player's name. |
| `time_color` | RGB | `[170, 170, 170]` | The period and game clock. |

### Display modes

| Key | Type | Default |
|---|---|---|
| `<league>.display_modes.live` | boolean | `true` |
| `<league>.display_modes.recent` | boolean | `true` |
| `<league>.display_modes.upcoming` | boolean | `true` |
| `<league>.display_modes.live_display_mode` | `switch` \| `scroll` | `switch` (**Advanced**) |
| `<league>.display_modes.recent_display_mode` | `switch` \| `scroll` | `switch` (**Advanced**) |
| `<league>.display_modes.upcoming_display_mode` | `switch` \| `scroll` | `switch` (**Advanced**) |

### Teams

| Key | Type | Default | What it does |
|---|---|---|---|
| `<league>.teams.favorite_teams` | array | `[]` | Teams to prioritise, by abbreviation. |
| `<league>.teams.favorite_teams_only` | boolean | `false` | Show only your teams' games. |
| `<league>.teams.show_all_live` | boolean | `false` | Show every live game regardless of favorites. |
| `<league>.teams.exclude_teams` | array | `[]` | **Advanced.** Teams to always hide, from the live rotation and from finals alike. Takes precedence over `favorite_teams` and `show_all_live`. |
| `<league>.teams.favorite_live_boost` | 1–5 | `2` | **Advanced.** Turns a favorite's live game gets per one turn for other live games. `1` is even rotation. |

### Filtering

See [The selection settings](#the-selection-settings). All **Advanced**.

| Key | Type | Default |
|---|---|---|
| `<league>.filtering.recent_games_to_show` | 1–20 | `5` |
| `<league>.filtering.upcoming_games_to_show` | 1–50 | `10` |
| `<league>.filtering.other_recent_games_to_show` | 0–20 | `5` |
| `<league>.filtering.other_upcoming_games_to_show` | 0–20 | `10` |
| `<league>.filtering.other_rotation_interval_seconds` | 0–86400 s | `1800` |
| `<league>.filtering.favorite_rotation_boost` | 1–5 | `1` |
| `<league>.filtering.other_games_min_quality` | `any` \| `ranked` | `ranked`. **Hidden on the NHL since 1.35.0; still offered on the two NCAA leagues, which have polls.** |
| `<league>.filtering.other_games_divisions` | array | `["fbs"]`. **Hidden from the config form since 1.35.0 — no hockey league has FBS/FCS rosters.** |

### Update intervals

All **Advanced**.

| Key | Type | Default (NHL / NCAA) | What it does |
|---|---|---|---|
| `<league>.update_intervals.base` | 15–300 s | `60` / `300` | **Hidden (still declared); has no effect.** Every manager replaces it with its own live/recent/upcoming interval before anything reads it. |
| `<league>.update_intervals.live` | 10–300 s | `30` / `60` | Refresh while a game is live. |
| `<league>.update_intervals.recent` | 60–86400 s | `3600` | Refresh for finished games. |
| `<league>.update_intervals.upcoming` | 60–86400 s | `3600` | Refresh for the schedule. |
| `<league>.update_intervals.odds` | 60–86400 s | `3600` | Refresh for betting odds. |
| `<league>.update_intervals.live_odds` | 30–3600 s | `60` | Refresh for betting odds while a game is live. |
| `<league>.update_intervals.stale_game_timeout` | 60–3600 s | `300` | Drop a live game the API has stopped updating. |

### Display durations

All **Advanced**.

| Key | Type | Default (NHL / NCAA) | What it does |
|---|---|---|---|
| `<league>.display_durations.base` | 5–60 s | `15` | **Hidden (still declared); has no effect.** No mode is named `base`. |
| `<league>.display_durations.live` | 5–120 s | `20` / `15` | Per-game time for live games. |
| `<league>.display_durations.non_favorite_live` | 0–120 s | `0` | Shorter turn for live games with no favorite. `0` means use the live duration for everything. |
| `<league>.display_durations.recent` | 5–60 s | `15` | Per-game time on the Recent screen. |
| `<league>.display_durations.upcoming` | 5–60 s | `15` | Per-game time on the Upcoming screen. |

### Display options

All **Advanced**.

| Key | Type | Default (NHL / NCAA) | What it does |
|---|---|---|---|
| `<league>.display_options.show_records` | boolean | `false` / `true` | Draw win-loss records in the bottom corners. |
| `<league>.display_options.show_ranking` | boolean | `false` / `true` | Draw poll rank badges where available. **Hidden on the NHL since 1.35.0; still offered on the two NCAA leagues, which have polls.** |
| `<league>.display_options.show_odds` | boolean | `false` | Draw betting odds. |
| `<league>.display_options.show_shots_on_goal` | boolean | `true` / `false` | Draw the shot line on live cards. |
| `<league>.display_options.show_powerplay` | boolean | `true` / `false` | Mark live games during a power play — see [Power play](#power-play). |
| `<league>.display_options.show_goal_scorer` | boolean | `false` | **NHL only.** A card naming the player who scored. Independent of the celebration — see [Goal scorer card](#goal-scorer-card). |
| `<league>.display_options.show_game_activity` | boolean | `false` | **NHL only.** Pop up shots, penalties and other plays along the bottom of the live scorebug on panels 32 rows or taller — see [Game activity pop-ups](#game-activity-pop-ups). |

![show_records on and off](../../docs/assets/hockey-scoreboard/show-records.png)

### Mode durations

How long the *whole mode* holds the board before the core rotates on. `null`
uses the dynamic calculation. All **Advanced**, and read by the LEDMatrix core
rather than by this plugin, which is why they do not appear in the plugin's own
source.

| Key | Type | Default |
|---|---|---|
| `<league>.mode_durations.live_mode_duration` | 10–600 s or `null` | `null` |
| `<league>.mode_durations.recent_mode_duration` | 10–600 s or `null` | `null` |
| `<league>.mode_durations.upcoming_mode_duration` | 10–600 s or `null` | `null` |

### Dynamic duration

All **Advanced**.

| Key | Type | Default |
|---|---|---|
| `<league>.dynamic_duration.enabled` | boolean | `false` |
| `<league>.dynamic_duration.max_duration_seconds` | 60–600 s | — |
| `<league>.dynamic_duration.modes.live.enabled` | boolean | `false` |
| `<league>.dynamic_duration.modes.live.max_duration_seconds` | 60–600 s | — |
| `<league>.dynamic_duration.modes.recent.enabled` | boolean | `false` |
| `<league>.dynamic_duration.modes.recent.max_duration_seconds` | 60–600 s | — |
| `<league>.dynamic_duration.modes.upcoming.enabled` | boolean | `false` |
| `<league>.dynamic_duration.modes.upcoming.max_duration_seconds` | 60–600 s | — |

### Scroll settings

All **Advanced**, and per league.

| Key | Type | Default | What it does |
|---|---|---|---|
| `<league>.scroll_settings.scroll_speed` | 1.0–200.0 px/s | `50.0` | Higher scrolls faster. |
| `<league>.scroll_settings.scroll_delay` | 0.001–0.1 s | `0.01` | Ignored; kept so saved configs still load. Scrolling is paced to the panel refresh; `scroll_speed` sets the speed. **Hidden from the config form since 1.35.0 (still declared).** |
| `<league>.scroll_settings.gap_between_games` | 8–128 px | `48` | Gap between game cards. |
| `<league>.scroll_settings.show_league_separators` | boolean | `true` | Draw the NHL shield or NCAA logos between leagues. |
| `<league>.scroll_settings.dynamic_duration` | boolean | `true` | Size the scroll duration from the content width. |
| `<league>.scroll_settings.game_card_width` | 32–512 px | `128` | Card width. Lower it on a multi-panel chain to fit more games on screen at once. |

## Matchup separator and the upcoming card middle

The **Matchup Card Layout** section (`scroll_card`) controls what sits between
the two crests before a game starts, and how the date and time are written.
Plugin-wide, not per league.

| Setting | Key | Default | What it does |
|---|---|---|---|
| Matchup Separator | `scroll_card.vs_text` | `VS` | Text between the teams: `VS`, `@`, `at`, `v`. The away side is always on the left, so `@` and `at` read as "away at home". Blank draws nothing. |
| Middle of an Upcoming Card | `scroll_card.upcoming_center` | `vs` | Scroll and Vegas cards: `vs`, `date_time`, or `none`. |
| Middle of a Full-Screen Upcoming Scoreboard | `scroll_card.switch_upcoming_center` | `date_time` | The same choice for the full-screen scoreboard, plus `inherit` to follow the row above. |
| Date Format | `scroll_card.date_format` | `abbrev` | Scroll and Vegas cards: `Sep 19`, `9/19`, `19 Sep`, `19/9`, or `Fri Sep 19`. |
| Full-Screen Date Format | `scroll_card.switch_date_format` | `numeric` | **Advanced.** The same for the full-screen scoreboard, plus `inherit`. It has its own default because the two displays disagree about what is normal. |
| Time Format | `scroll_card.time_format` | `12h` | 12- or 24-hour clock. |
| Show Date / Show Time | `scroll_card.show_date`, `scroll_card.show_time` | `true` | Drop either line from the scroll and Vegas cards. |
| Full-Screen Show Date / Show Time | `scroll_card.switch_show_date`, `scroll_card.switch_show_time` | `true` | The same for the full-screen upcoming scoreboard. Separate switches because Show Date / Show Time predate that display reading the block. |
| Full-Screen Recent Date | `scroll_card.switch_recent_show_date` | `true` | Draw the date a finished game was played along the bottom of the full-screen recent scoreboard, written in the Full-Screen Date Format. |
| Swap Date and Time | `scroll_card.swap_date_time` | `false` | Flip the two lines. Each display starts from its own order, so this flips rather than forces. |

The centre-gap settings size the scroll and Vegas card's middle strip only — the
full-screen scoreboard pins its crests to the panel edges and is unaffected.

| Key | Type | Default | What it does |
|---|---|---|---|
| `scroll_card.center_gap` | 0–64 px | unset | Pixels kept clear down the middle. Unset scales with card width; `0` restores edge-to-edge logos. |
| `scroll_card.center_gap_ratio` | 0.0–0.6 | `0.28` | **Advanced.** Fraction of card width used when the gap is not pinned. |
| `scroll_card.center_gap_min` | 0–64 px | `22` | **Advanced.** Floor for the scaled gap. |
| `scroll_card.center_gap_max` | 0–96 px | `40` | **Advanced.** Ceiling for the scaled gap. |

## Fonts, colours and layout

Seven text elements, each with `font`, `font_size`, and `text_color`, under
`customization.<element>`. All **Advanced**.

| Element | Default font | Default size | Draws |
|---|---|---|---|
| `score_text` | `PressStart2P-Regular.ttf` | `10` | The score, and the matchup separator on an upcoming card |
| `period_text` | `PressStart2P-Regular.ttf` | `8` | The period, and the date/time on an upcoming scoreboard |
| `team_name` | `PressStart2P-Regular.ttf` | `8` | Team names and abbreviations |
| `status_text` | `4x6-font.ttf` | `6` | Status lines such as "Next Game" |
| `detail_text` | `4x6-font.ttf` | `6` | Small detail lines, including the shot line |
| `rank_text` | `PressStart2P-Regular.ttf` | `10` | Rank badges |
| `odds_text` | `4x6-font.ttf` | `6` | Betting odds (defaults to green, `[0, 255, 0]`) |

Colours are `[r, g, b]` or `"#RRGGBB"`. Every default is white except
`odds_text`. Odds sizes snap to the face's pixel grid to stay crisp:
`4x6-font.ttf` to 7, 14, 21; press_start to 8, 16. Every
`customization.<element>` object sets `additionalProperties: false`.

```json
{
  "customization": {
    "score_text": { "text_color": [255, 200, 0] },
    "status_text": { "text_color": "#00A0FF" }
  }
}
```

### Layout offsets

Nudge any element in pixels. All default to `0`, all **Advanced**, all under
`customization.layout.<element>`, and all set `additionalProperties: false`.

| Element | Keys | Measured from |
|---|---|---|
| `home_logo`, `away_logo` | `x_offset`, `y_offset` | Default logo position |
| `score` | `x_offset`, `y_offset` | Panel centre |
| `status_text` | `x_offset`, `y_offset` | Centre horizontally, top vertically |
| `date` | `x_offset`, `y_offset` | Centre horizontally, default position vertically |
| `time` | `x_offset`, `y_offset` | Centre horizontally, the date's position vertically |
| `records` | `away_x_offset`, `home_x_offset`, `y_offset` | Away from the left, home from the right, both from the bottom |
| `odds` | `x_offset`, `y_offset` | Default odds position |

### Logo size

`customization.layout.home_logo.scale` and `away_logo.scale` (**Advanced**,
"Logo Size" in the web UI) size the logos on the live, recent and upcoming
cards. `1.0`, the default, is the classic look: logos 1.5x the panel height,
running off the top, bottom and sides. Lower it to keep more of each logo on
the panel; at `0.67` or below a logo fits the panel height and is drawn whole,
with no part pushed off the edge. Range `0.3`-`1.5`. Scroll and Vegas cards
already fit their logos to the card and are not affected.

## Favorite team result colours

A run of games against the same opponent is hard to read at a glance: in scroll
and Vegas mode the same two crests go past several times and only the digits
change. Turn this on to colour a finished game's score by how your team did.

| Key | Type | Default |
|---|---|---|
| `customization.favorite_result_colors.enabled` | boolean | `false` |
| `customization.favorite_result_colors.win_color` | `[r, g, b]` | `[0, 255, 0]` |
| `customization.favorite_result_colors.loss_color` | `[r, g, b]` | `[255, 0, 0]` |
| `customization.favorite_result_colors.tie_color` | `[r, g, b]` | `[255, 200, 0]` |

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

- Only finished games are coloured; live and upcoming cards are untouched.
- A game needs **exactly one** favorite team. Neither side or both, and the score
  keeps its normal colour.
- The three colours are Advanced settings.

This tint is applied by the LEDMatrix core rather than by the plugin, which is
why the keys do not appear in this plugin's source.

## Vegas ticker: seeing live games more often

By default a live game **takes over** the display. To keep the marquee scrolling
and still see scores, set this in the **core** config — not in this plugin's
settings:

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
cycle. These weights let this plugin claim several slots per cycle, spaced
evenly through it. `live_weight` applies whenever this scoreboard has a live
game; `favorite_live_weight` when one of your teams is playing. That distinction
has to be made here rather than in the core, which can tell *that* a game is
live but not *whose*.

- The weight is per **plugin**, not per game. With four games live this
  scoreboard still occupies one slot at a time and picks between its own games
  using `favorite_live_boost`.
- More slots make the cycle **longer**, not faster.

## Data source

ESPN's public site API, no key required:

- NHL: `https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard`
- NCAA men's: `.../hockey/mens-college-hockey/scoreboard`
- NCAA women's: `.../hockey/womens-college-hockey/scoreboard`

The OHL and PWHL come from HockeyTech's public scorebar feed instead,
`https://lscluster.hockeytech.com/feed/index.php?feed=modulekit&view=scorebar`,
with the public key each league's website uses. A schedule window is fetched at
most once every five minutes and shared by Recent and Upcoming; the live mode
asks for today's games at the live update interval. If the feed is unreachable
the last copy is kept on screen.

The World Juniors come from the IIHF,
`https://game-center-api.iihf.com/game-center/tournaments/<id>/schedule`, on the
same schedule, plus one play-by-play request per live game at each live poll.

Crests are downloaded on first sight and cached under
`assets/sports/nhl_logos/`, `assets/sports/ncaa_mens_logos/`, and
`assets/sports/ncaa_womens_logos/`; OHL crests come from the feed's own logo
URLs into `assets/sports/ohl_logos/`. PWHL crests ship with the plugin in
`assets/pwhl_logos/`, and World Juniors flags in `assets/wjc_logos/`; one missing
there is downloaded into the same folder. If a download fails, a placeholder is generated from the team
abbreviation.

## Example configurations

### NHL only

```json
{
  "hockey-scoreboard": {
    "enabled": true,
    "nhl": {
      "enabled": true,
      "teams": { "favorite_teams": ["BOS", "TOR", "NYR"] },
      "display_options": { "show_shots_on_goal": true, "show_records": true }
    }
  }
}
```

### NCAA men's only

```json
{
  "hockey-scoreboard": {
    "enabled": true,
    "nhl": { "enabled": false },
    "ncaa_mens": {
      "enabled": true,
      "teams": { "favorite_teams": ["BU", "DEN", "MIN"] },
      "live_priority": true
    }
  }
}
```

### All three leagues

```json
{
  "hockey-scoreboard": {
    "enabled": true,
    "defaults": { "display_duration": 15 },
    "nhl": {
      "enabled": true,
      "teams": { "favorite_teams": ["BOS"] }
    },
    "ncaa_mens": {
      "enabled": true,
      "teams": { "favorite_teams": ["BU"] }
    },
    "ncaa_womens": {
      "enabled": true,
      "teams": { "favorite_teams": ["WIS"] }
    }
  }
}
```

With three leagues enabled, nine modes enter the rotation and any one league's
games come round roughly a third as often. Disabling the modes you do not watch
— say, every league's Upcoming screen — is usually better than shortening
durations.

### OHL and PWHL

```json
{
  "hockey-scoreboard": {
    "enabled": true,
    "nhl": { "enabled": false },
    "ohl": {
      "enabled": true,
      "teams": { "favorite_teams": ["LDN", "OTT"] }
    },
    "pwhl": {
      "enabled": true,
      "teams": { "favorite_teams": ["TOR"] }
    }
  }
}
```

## Troubleshooting

**Nothing appears.** Check that `enabled` is on, and that the league's own
`enabled` is on — both NCAA leagues, the OHL, the PWHL and the World
Juniors are off by default. The PWHL season runs roughly November to May, so out of season its
Recent screen is empty.

**Shots on goal never show.** Confirm
`<league>.display_options.show_shots_on_goal` is `true`; the NCAA leagues
default it to `false`, and the `defaults` copy does not override the per-league
one.

**Power play never shows.** Confirm `<league>.display_options.show_powerplay`
is `true` (the NCAA leagues default it to `false`). The marker only appears on
live games, and only while ESPN's feed reports a power play.

**Records or rank badges are on when I turned them off.** You changed the
`defaults` copy. The per-league `display_options` copy wins, and both NCAA
leagues default those to `true`.

**Start times look like UTC.** The plugin could not read your global timezone.
Set `timezone` under Advanced Settings to your IANA zone.

**The same few games keep repeating.** That is the pool cycling. Lower
`other_rotation_interval_seconds` for faster turnover rather than raising the
pool size — a larger pool makes the lap longer, so each game appears less often,
not more.

**A finished game disappeared too soon.** Raise `schedule_lookback_days`
(default 14).

**A game I know about never appears.** It may be beyond
`schedule_lookahead_days` (default 7). A game outside that horizon is never
fetched.

## License

See `LICENSE`.
