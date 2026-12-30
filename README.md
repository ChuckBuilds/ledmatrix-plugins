# LEDMatrix Official Plugins

[![Plugins](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FChuckBuilds%2Fledmatrix-plugins%2Fmain%2Fplugins.json&query=%24.plugins.length&label=plugins&color=blue)](./plugins.json)
[![License](https://img.shields.io/badge/license-GPL--3.0-green)](LICENSE)
[![Discord](https://img.shields.io/badge/Discord-community-5865F2?logo=discord&logoColor=white)](https://discord.gg/RdrC37rEag)
[![GitHub Stars](https://img.shields.io/github/stars/ChuckBuilds/ledmatrix-plugins?style=flat&color=yellow)](https://github.com/ChuckBuilds/ledmatrix-plugins)

> Official plugin repository for [LEDMatrix](https://github.com/ChuckBuilds/LEDMatrix) &middot; [Installation](#quick-install) &middot; [Plugins](#available-plugins) &middot; [Development](#3rd-party-plugin-development) &middot; [Support](#support--community)

---

## See it in action

<table>
  <tr>
    <td align="center">
      <a href="./plugins/football-scoreboard/">
        <img width="384" height="96" src="https://github.com/user-attachments/assets/3561386b-1327-415d-92bc-f17f7e446984" alt="Football Scoreboard" />
        <br /><sub><b>Football</b></sub>
      </a>
    </td>
    <td align="center">
      <a href="./plugins/hockey-scoreboard/">
        <img width="384" height="96" src="https://github.com/user-attachments/assets/1d32b4d9-7d01-4cb2-896b-bc9c889bf188" alt="Hockey Scoreboard" />
        <br /><sub><b>Hockey</b></sub>
      </a>
    </td>
  </tr>
  <tr>
    <td align="center">
      <a href="./plugins/ledmatrix-weather/">
        <img width="384" height="96" src="https://github.com/user-attachments/assets/346817dc-3ff1-4491-a5ad-e70747acf6d0" alt="Weather Display" />
        <br /><sub><b>Weather</b></sub>
      </a>
    </td>
    <td align="center">
      <a href="./plugins/ledmatrix-music/">
        <img width="384" height="96" src="https://github.com/user-attachments/assets/3317fd98-d73b-4ec0-8570-a2f38794c7cb" alt="Music Player" />
        <br /><sub><b>Music</b></sub>
      </a>
    </td>
  </tr>
  <tr>
    <td align="center">
      <a href="./plugins/christmas-countdown/">
        <img width="384" height="96" src="https://github.com/user-attachments/assets/899cb576-e7bc-41ee-853e-100395fc22dc" alt="Christmas Countdown" />
        <br /><sub><b>Christmas Countdown</b></sub>
      </a>
    </td>
    <td align="center">
      <a href="./plugins/football-scoreboard/">
        <img width="384" height="96" src="https://github.com/user-attachments/assets/a5361ddf-5472-4724-9665-1783db4eb3d1" alt="Football Scoreboard" />
        <br /><sub><b>Football Scoreboard</b></sub>
      </a>
    </td>
  </tr>
</table>

> Each plugin links to its own README with more screenshots and configuration details.

---

## Quick Install

**Web Interface (Recommended):**
1. Open `http://your-pi-ip:5000`
2. Open the **Plugin Manager** tab
3. Find the plugin you want in the **Plugin Store** section and click
   **Install**

**API:**
```bash
curl -X POST http://your-pi-ip:5000/api/v3/plugins/install \
  -H "Content-Type: application/json" \
  -d '{"plugin_id": "football-scoreboard"}'
```

---

## Available Plugins

### Sports (20)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Football Scoreboard](./plugins/football-scoreboard/) | NFL & NCAA Football live scores, down/distance, possession | <a href="./plugins/football-scoreboard/"><img src="./docs/assets/football-scoreboard/hero.png" width="240" alt="football-scoreboard on an LED panel"></a> |
| [Hockey Scoreboard](./plugins/hockey-scoreboard/) | NHL, NCAA, OHL, PWHL & World Juniors hockey live scores and schedules | <a href="./plugins/hockey-scoreboard/"><img src="./docs/assets/hockey-scoreboard/hero.png" width="240" alt="hockey-scoreboard on an LED panel"></a> |
| [Basketball Scoreboard](./plugins/basketball-scoreboard/) | NBA, NCAA & WNBA live scores and schedules | <a href="./plugins/basketball-scoreboard/"><img src="./docs/assets/basketball-scoreboard/hero.png" width="240" alt="basketball-scoreboard on an LED panel"></a> |
| [Baseball Scoreboard](./plugins/baseball-scoreboard/) | MLB, MiLB & NCAA Baseball live scores | <a href="./plugins/baseball-scoreboard/"><img src="./docs/assets/baseball-scoreboard/hero.png" width="240" alt="baseball-scoreboard on an LED panel"></a> |
| [Soccer Scoreboard](./plugins/soccer-scoreboard/) | Premier League, La Liga, Bundesliga, Serie A, Ligue 1, MLS | <a href="./plugins/soccer-scoreboard/"><img src="./docs/assets/soccer-scoreboard/hero.png" width="240" alt="soccer-scoreboard on an LED panel"></a> |
| [Lacrosse Scoreboard](./plugins/lacrosse-scoreboard/) | NCAA lacrosse live scores and schedules | <a href="./plugins/lacrosse-scoreboard/"><img src="./docs/assets/lacrosse-scoreboard/hero.png" width="240" alt="lacrosse-scoreboard on an LED panel"></a> |
| [Cricket Scoreboard](./plugins/cricket-scoreboard/) | Live, recent & upcoming international (Test/ODI/T20I) and major domestic cricket | <a href="./plugins/cricket-scoreboard/"><img src="./docs/assets/cricket-scoreboard/hero.png" width="240" alt="cricket-scoreboard on an LED panel"></a> |
| [AFL Scoreboard](./plugins/afl-scoreboard/) | Australian Football League live, recent & upcoming games | <a href="./plugins/afl-scoreboard/"><img src="./docs/assets/afl-scoreboard/hero.png" width="240" alt="afl-scoreboard on an LED panel"></a> |
| [NRL Scoreboard](./plugins/nrl-scoreboard/) | National Rugby League live, recent & upcoming games | <a href="./plugins/nrl-scoreboard/"><img src="./docs/assets/nrl-scoreboard/hero.png" width="240" alt="nrl-scoreboard on an LED panel"></a> |
| [F1 Scoreboard](./plugins/f1-scoreboard/) | Formula 1 race results, schedules, and standings | <a href="./plugins/f1-scoreboard/"><img src="./docs/assets/f1-scoreboard/hero.png" width="240" alt="f1-scoreboard on an LED panel"></a> |
| [F1 Live](https://github.com/BigC07/ledmatrix-f1-live) | Formula 1 live timing from F1's own feed: live race, qualifying and practice boards, flags, fastest lap, winner and podium &mdash; *third-party, by [BigC07](https://github.com/BigC07)* | <a href="https://github.com/BigC07/ledmatrix-f1-live"><img src="./docs/assets/f1-live/hero.png" width="240" alt="f1-live on an LED panel"></a> |
| [UFC Scoreboard](./plugins/ufc-scoreboard/) | UFC/MMA live fights, fighter headshots, records, odds & results &mdash; *by [LegoGuy1000](https://github.com/legoguy1000)* | <a href="./plugins/ufc-scoreboard/"><img src="./docs/assets/ufc-scoreboard/hero.png" width="240" alt="ufc-scoreboard on an LED panel"></a> |
| [Odds Ticker](./plugins/odds-ticker/) | Betting odds & lines across NFL, NBA, MLB, NHL, NCAA | <a href="./plugins/odds-ticker/"><img src="./docs/assets/odds-ticker/hero.png" width="240" alt="odds-ticker on an LED panel"></a> |
| [Masters Tournament](./plugins/masters-tournament/) | Live Masters golf leaderboard, hole tracking, player cards | <a href="./plugins/masters-tournament/"><img src="./docs/assets/masters-tournament/hero.png" width="240" alt="masters-tournament on an LED panel"></a> |
| [NFL Draft](./plugins/nfl-draft/) | Projected & live NFL draft picks from ESPN | <a href="./plugins/nfl-draft/"><img src="./docs/assets/nfl-draft/hero.png" width="240" alt="nfl-draft on an LED panel"></a> |
| [March Madness](./plugins/march-madness/) | NCAA tournament bracket tracker with round branding and live scores | <a href="./plugins/march-madness/"><img src="./docs/assets/march-madness/hero.png" width="240" alt="march-madness on an LED panel"></a> |
| [NFL Stat Leaders](./plugins/nfl-stat-leaders/) | Scrolling NFL statistical leaderboards: passing, rushing & receiving yards and TDs, plus receptions, sacks, INTs, tackles & passer rating | <a href="./plugins/nfl-stat-leaders/"><img src="./docs/assets/nfl-stat-leaders/hero.png" width="240" alt="nfl-stat-leaders on an LED panel"></a> |
| [Fantasy Blitz](./plugins/fantasy-blitz/) | Arcade-style NFL fantasy football: top scorers as player cards, big plays, busts, waiver pickups and injuries | <a href="./plugins/fantasy-blitz/"><img src="./docs/assets/fantasy-blitz/hero.png" width="240" alt="fantasy-blitz on an LED panel"></a> |
| [Sports Leaderboard](./plugins/ledmatrix-leaderboard/) | League standings, rankings, conference records | <a href="./plugins/ledmatrix-leaderboard/"><img src="./docs/assets/ledmatrix-leaderboard/hero.png" width="240" alt="ledmatrix-leaderboard on an LED panel"></a> |
| [Olympics Countdown](./plugins/olympics/) | Countdown to next Olympics with live medal counts | <a href="./plugins/olympics/"><img src="./docs/assets/olympics/hero.png" width="240" alt="olympics on an LED panel"></a> |

### Financial (2)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Stocks Ticker](./plugins/ledmatrix-stocks/) | Real-time stock & crypto prices with charts | <a href="./plugins/ledmatrix-stocks/"><img src="./docs/assets/ledmatrix-stocks/hero.png" width="240" alt="ledmatrix-stocks on an LED panel"></a> |
| [Stock News](./plugins/stock-news/) | Financial headlines from RSS feeds | <a href="./plugins/stock-news/"><img src="./docs/assets/stock-news/hero.png" width="240" alt="stock-news on an LED panel"></a> |

### Time & Calendar (5)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Simple Clock](./plugins/clock-simple/) | Time and date display | <a href="./plugins/clock-simple/"><img src="./docs/assets/clock-simple/hero.png" width="240" alt="clock-simple on an LED panel"></a> |
| [7-Segment Clock](./plugins/7-segment-clock/) | Retro-style 7-segment clock with customizable colors | <a href="./plugins/7-segment-clock/"><img src="./docs/assets/7-segment-clock/hero.png" width="240" alt="7-segment-clock on an LED panel"></a> |
| [Google Calendar](./plugins/calendar/) | Upcoming events from Google Calendar | <a href="./plugins/calendar/"><img src="./docs/assets/calendar/hero.png" width="240" alt="calendar on an LED panel"></a> |
| [Geochron World Clock](./plugins/geochron/) | World map with the real-time day/night terminator | <a href="./plugins/geochron/"><img src="./docs/assets/geochron/hero.png" width="240" alt="geochron on an LED panel"></a> |
| [ChromaClock Wide](./plugins/chromaclock-wide/) | Native-width animated clock with 28 styles for wide panels (designed on 320x32) | <a href="./plugins/chromaclock-wide/"><img src="./docs/assets/chromaclock-wide/hero.png" width="240" alt="chromaclock-wide on an LED panel"></a> |

### Weather (3)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Weather Display](./plugins/ledmatrix-weather/) | Current conditions, hourly & daily forecasts (Open-Meteo) | <a href="./plugins/ledmatrix-weather/"><img src="./docs/assets/ledmatrix-weather/hero.png" width="240" alt="ledmatrix-weather on an LED panel"></a> |
| [Latest Earthquake](./plugins/latest-earthquake/) | Most recent big earthquake worldwide: magnitude, place and how long ago (USGS) | <a href="./plugins/latest-earthquake/"><img src="./docs/assets/latest-earthquake/hero.png" width="240" alt="latest-earthquake on an LED panel"></a> |
| [Tide Display](./plugins/tide-display/) | Coastal tides with animated wave level, schedule & 24-hour chart (NOAA) | <a href="./plugins/tide-display/"><img src="./docs/assets/tide-display/hero.png" width="240" alt="tide-display on an LED panel"></a> |

### Media (4)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Jellyfin Now Playing](./plugins/jellyfin-now-playing/) | Poster, title and playback progress from your Jellyfin server | <a href="./plugins/jellyfin-now-playing/"><img src="./docs/assets/jellyfin-now-playing/hero.png" width="240" alt="jellyfin-now-playing on an LED panel"></a> |
| [Music Player](./plugins/ledmatrix-music/) | Now playing with album art (Spotify & YouTube Music) | <a href="./plugins/ledmatrix-music/"><img src="./docs/assets/ledmatrix-music/hero.png" width="240" alt="ledmatrix-music on an LED panel"></a> |
| [Static Image Display](./plugins/static-image/) | Image display with scaling and transparency | <a href="./plugins/static-image/"><img src="./docs/assets/static-image/hero.png" width="240" alt="static-image on an LED panel"></a> |
| [Upcoming Episodes & Movies](./plugins/upcoming-media/) | Next TV episodes (Sonarr or Jellyfin) and movie releases (Radarr) with art, S3E4, date and runtime | <a href="./plugins/upcoming-media/"><img src="./docs/assets/upcoming-media/hero.png" width="240" alt="upcoming-media on an LED panel"></a> |

### Content (2)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [News Ticker](./plugins/news/) | RSS news headlines from ESPN, NCAA, custom sources | <a href="./plugins/news/"><img src="./docs/assets/news/hero.png" width="240" alt="news on an LED panel"></a> |
| [Of The Day](./plugins/of-the-day/) | Daily quotes, Bible verses, word of the day | <a href="./plugins/of-the-day/"><img src="./docs/assets/of-the-day/hero.png" width="240" alt="of-the-day on an LED panel"></a> |

### Integrations (4)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [BirdNET-Go](./plugins/birdnet-go/) | Live bird detections and daily species stats from a BirdNET-Go server | <a href="./plugins/birdnet-go/"><img src="./docs/assets/birdnet-go/hero.png" width="240" alt="birdnet-go on an LED panel"></a> |
| [MQTT Notifications](./plugins/mqtt-notifications/) | HomeAssistant notifications via MQTT | <a href="./plugins/mqtt-notifications/"><img src="./docs/assets/mqtt-notifications/hero.png" width="240" alt="mqtt-notifications on an LED panel"></a> |
| [On Air Light](./plugins/on-air/) | Broadcast ON AIR tally light, triggered remotely via MQTT / Home Assistant | <a href="./plugins/on-air/"><img src="./docs/assets/on-air/hero.png" width="240" alt="on-air on an LED panel"></a> |
| [Moonraker-Klipper](./plugins/moonraker-klipper/) | Klipper 3D printers via Moonraker: print thumbnail, progress, temperatures and ETA, one printer at a time | <a href="./plugins/moonraker-klipper/"><img src="./docs/assets/moonraker-klipper/hero.png" width="240" alt="moonraker-klipper on an LED panel"></a> |

### Productivity (2)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Pomodoro Timer](./plugins/pomodoro-timer/) | Focus/break timer with MQTT control and Home Assistant discovery | <a href="./plugins/pomodoro-timer/"><img src="./plugins/pomodoro-timer/assets/hero.png" width="240" alt="pomodoro-timer on an LED panel"></a> |
| [Incoming Packages](./plugins/incoming-packages/) | Rotating carrier cards for packages arriving today, via Home Assistant, AfterShip or Parcel | <a href="./plugins/incoming-packages/"><img src="./docs/assets/incoming-packages/hero.png" width="240" alt="incoming-packages on an LED panel"></a> |

### Games (2)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Blackjack](./plugins/blackjack/) | A hand of Las Vegas blackjack per rotation, dealt off a shuffled shoe and played by basic strategy | <a href="./plugins/blackjack/"><img src="./plugins/blackjack/assets/hero.png" width="240" alt="blackjack on an LED panel"></a> |
| [WoW: Forever Characters](./plugins/wow-forever/) | Your World of Warcraft: Forever characters: animated cards with level, XP and rested XP, PvP rank and honor, reputations, mail and level-up celebrations | <a href="./plugins/wow-forever/"><img src="./docs/assets/wow-forever/hero.png" width="240" alt="wow-forever on an LED panel"></a> |

### Custom (3)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Flight Tracker](./plugins/ledmatrix-flights/) | Real-time ADS-B aircraft tracking with map display | <a href="./plugins/ledmatrix-flights/"><img src="./docs/assets/ledmatrix-flights/hero.png" width="240" alt="ledmatrix-flights on an LED panel"></a> |
| [Countdown Display](./plugins/countdown/) | Customizable countdowns for birthdays, events, holidays | <a href="./plugins/countdown/"><img src="./docs/assets/countdown/hero.png" width="240" alt="countdown on an LED panel"></a> |
| [Election Results](./plugins/ledmatrix-elections/) | Live election results ticker with full-screen race interrupts | <a href="./plugins/ledmatrix-elections/"><img src="./docs/assets/ledmatrix-elections/hero.png" width="240" alt="ledmatrix-elections on an LED panel"></a> |

### Holiday (2)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Christmas Countdown](./plugins/christmas-countdown/) | Festive countdown with Christmas tree display | <a href="./plugins/christmas-countdown/"><img src="./docs/assets/christmas-countdown/hero.png" width="240" alt="christmas-countdown on an LED panel"></a> |
| [Santa's Countdown](https://github.com/BigC07/ledmatrix-santa-countdown) | Animated Christmas countdown for kids: fourteen scenes drawn in code &mdash; Santa's sleigh, elves, snowmen, an advent calendar, a Nice List and a Christmas Eve Santa tracker &mdash; *third-party, by [BigC07](https://github.com/BigC07)* | <a href="https://github.com/BigC07/ledmatrix-santa-countdown"><img src="./docs/assets/santa-countdown/hero.png" width="240" alt="santa-countdown on an LED panel"></a> |

### Social (1)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [YouTube Stats](./plugins/youtube-stats/) | Channel subscriber count, total views | <a href="./plugins/youtube-stats/"><img src="./docs/assets/youtube-stats/hero.png" width="240" alt="youtube-stats on an LED panel"></a> |

### Text (1)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Scrolling Text](./plugins/text-display/) | Custom scrolling/static text with configurable fonts and colors | <a href="./plugins/text-display/"><img src="./docs/assets/text-display/hero.png" width="240" alt="text-display on an LED panel"></a> |

### System (1)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Web UI Info](./plugins/web-ui-info/) | Displays web UI URL for device access | <a href="./plugins/web-ui-info/"><img src="./docs/assets/web-ui-info/hero.png" width="240" alt="web-ui-info on an LED panel"></a> |

### Development (1)

| Plugin | Description | Preview |
|--------|-------------|---------|
| [Hello World](./plugins/hello-world/) | Plugin development example and starter template | <a href="./plugins/hello-world/"><img src="./docs/assets/hello-world/hero.png" width="240" alt="hello-world on an LED panel"></a> |

---

## Community Contributors

LEDMatrix is open to community plugin contributions! The following plugins were built or contributed by community members:

| Plugin | Contributor | Contribution |
|--------|-------------|--------------|
| [UFC Scoreboard](./plugins/ufc-scoreboard/) | [@LegoGuy1000](https://github.com/legoguy1000) | Original UFC/MMA implementation ([PR #137](https://github.com/ChuckBuilds/LEDMatrix/pull/137)) |

### Third-party plugins in the registry

The plugin store also aggregates plugins hosted in their own repositories. These
are installed the same way, but have no **Verified** badge in the web UI. They live
outside this monorepo, so review their source before installing.

| Plugin | Author | Repository |
|--------|--------|------------|
| GIF Player | [@ant456](https://github.com/ant456) | [ledmatrix-gif-player](https://github.com/ant456/ledmatrix-gif-player) — animated GIFs with an upload portal |
| PGA Tour Leaderboard | [@sarjent](https://github.com/sarjent) | [ledmatrix-golf](https://github.com/sarjent/ledmatrix-golf) — PGA Tour leaderboard via ESPN |
| Plex Marquee | [@ant456](https://github.com/ant456) | [ledmatrix-plex-marquee](https://github.com/ant456/ledmatrix-plex-marquee) — cinema marquee art via Fanart.tv |
| Dresden Departures | [@ryug0](https://github.com/ryug0) | [ledmatrix-dresden-departures](https://github.com/ryug0/ledmatrix-dresden-departures) — Dresden VVO departure board |
| Tidbyt Baseball Scoreboard | [@trsadler](https://github.com/trsadler) | [MLB-Scoreboard-LEDMatrix](https://github.com/trsadler/MLB-Scoreboard-LEDMatrix) — split team-color MLB live scoreboard |
| F1 Live | [@BigC07](https://github.com/BigC07) | [ledmatrix-f1-live](https://github.com/BigC07/ledmatrix-f1-live) — F1 Scoreboard fork with live timing, flags and the podium from F1's live feed |
| Santa's Countdown | [@BigC07](https://github.com/BigC07) | [ledmatrix-santa-countdown](https://github.com/BigC07/ledmatrix-santa-countdown) — animated Christmas countdown for kids, all art drawn in code, no network |
| Sleeper Fantasy | [@ant456](https://github.com/ant456) | [ledmatrix-sleeper-fantasy](https://github.com/ant456/ledmatrix-sleeper-fantasy) — fantasy football matchups and scores from Sleeper |
| NASCAR Race Leaderboard | [@crazzybrad](https://github.com/crazzybrad) | [LEDMATRIX-NASCAR-PLUGIN](https://github.com/crazzybrad/LEDMATRIX-NASCAR-PLUGIN) — live NASCAR lap status, favourite-driver position and rotating leaderboard pages |
| Home Assistant | [@airbornetrooper82573](https://github.com/airbornetrooper82573) | [LEDMatrix-Home-Assistant](https://github.com/airbornetrooper82573/LEDMatrix-Home-Assistant) — Home Assistant entities, calendars and priority alerts, with guided setup and entity discovery |
| Plex Showtime | [@airbornetrooper82573](https://github.com/airbornetrooper82573) | [LEDMatrix-Plex-Showtime](https://github.com/airbornetrooper82573/LEDMatrix-Plex-Showtime) — Plex Now Playing, Recently Added and Recently Played with scrolling titles and artwork |
| Glooko | [@jakejayeden](https://github.com/jakejayeden) | [ledmatrix-glooko](https://github.com/jakejayeden/ledmatrix-glooko) — latest glucose, trend, insulin on board and Omnipod 5 mode from Glooko with a glucose graph; informational only, needs a Glooko login |
| Live Market Ticker | [@BigC07](https://github.com/BigC07) | [ledmatrix-live-market-ticker](https://github.com/BigC07/ledmatrix-live-market-ticker) — Dow, S&P 500, NASDAQ or your own Yahoo Finance symbols as live score-bug cards with the day's chart, futures at night; no API key |
| AssetFeed Mentions & Mood | [@assetfeed](https://github.com/assetfeed) | [ledmatrix-assetfeed](https://github.com/assetfeed/ledmatrix-assetfeed) — scrolling crypto and stock tickers with a mentions arrow and a mood word from AssetFeed's sentiment index; needs an AssetFeed API key |
| 22 animations and sports plugins | [@asinger720](https://github.com/asinger720) | [ledmatrix-plugins](https://github.com/asinger720/ledmatrix-plugins) — Astronaut Float, Hoops Kid, Sunny Beach, Home Run, Touchdown, Game Day, Under the Sea, Snow Day, Santa's Sleigh, Mount Olympus, Pegasus, Poseidon's Sea, Tennis Match, Surf Kid, Strike Cam, Race Day, Long Jump, Triple Jump, Discus, Relay Race, Super Mario Side-Scroller and Spider-Man Web-Swinger |


Want to see your plugin here? Check out [3rd Party Plugin Development](#3rd-party-plugin-development) below or submit a plugin via [Discord](https://discord.gg/RdrC37rEag).

---

## Installation & Usage

### Plugin Store (Recommended)

The **Plugin Store** in the LEDMatrix web interface automatically fetches the latest plugins from this registry:
- Browse and search plugins
- One-click installation
- Automatic updates
- Configuration management

### Manual Installation

Clone this repository and copy the plugin you want into your LEDMatrix
installation's configured plugins directory (default `plugin-repos/`):

```bash
git clone https://github.com/ChuckBuilds/ledmatrix-plugins.git
cp -r ledmatrix-plugins/plugins/football-scoreboard /path/to/LEDMatrix/plugin-repos/
```

The directory name on the destination must match the plugin's `id` in
its `manifest.json`. Restart the LEDMatrix display service afterward
so the loader picks up the new plugin.

> **Note:** See individual plugin README files for detailed setup
> instructions and configuration.

---

## Installing 3rd Party Plugins

LEDMatrix supports installing plugins from any GitHub repository, not just this registry.

### Via Plugin Manager Tab

1. Open the LEDMatrix web interface (`http://your-pi-ip:5000`)
2. Navigate to **Plugin Manager** tab
3. Scroll to **"Install from GitHub"** section

### Single Plugin Installation

1. Enter the GitHub repository URL (e.g., `https://github.com/user/ledmatrix-my-plugin`)
2. Optionally specify a branch
3. Click **Install**

### Registry/Monorepo Installation

1. Enter a registry repository URL (e.g., `https://github.com/user/their-plugins`)
2. Click **Load Registry** to browse available plugins
3. Click **Install** on any plugin

### Important Notes

- Plugins from a repository you added yourself show a **Custom** badge; official ones show **Verified**
- Review plugin code before installing from untrusted sources
- Manual updates required unless the repository is saved

---

## For Maintainers

### Repository Structure

```
ledmatrix-plugins/
  plugins.json           # Plugin registry (auto-updated from manifests)
  update_registry.py     # Sync registry versions from local manifests
  plugins/
    football-scoreboard/ # Each plugin has its own directory
      manifest.json
      manager.py
      config_schema.json
      requirements.txt
      README.md
    hockey-scoreboard/
    ...
```

### Setup

Install the git pre-commit hook so `plugins.json` stays in sync automatically:

```bash
cp scripts/pre-commit .git/hooks/pre-commit
```

### Updating Plugin Versions

After making changes to a plugin:

1. Bump `version` in the plugin's `manifest.json`
2. Commit — the pre-commit hook automatically syncs `plugins.json`

```bash
# Manual alternative (if hook isn't installed):
python update_registry.py           # Update plugins.json
python update_registry.py --dry-run # Preview changes
```

---

## 3rd Party Plugin Development

### Let an AI assistant write it

You don't need to know Python. Pick the row that fits you:

| You use | Do this |
|---|---|
| A chat (ChatGPT, Claude, Gemini, …) | Paste in [`docs/LLM_PLUGIN_GUIDE.md`](./docs/LLM_PLUGIN_GUIDE.md), then say what you want: "Make a plugin that shows how many days are left until my holiday, on a 128x32 panel." |
| Claude Code | Install the skill below, then ask |
| Codex, Cursor, Gemini CLI or another coding assistant | Open it in a clone of this repository: "Read AGENTS.md, then make a LEDMatrix plugin that shows …. My panel is 128x32. Run the check and show me the picture." |

When something is wrong, tell the assistant what the panel shows and what you
expected, and paste the lines from the **Logs** tab that name the plugin. Leave out
keys and passwords. A plugin has full access to the device it runs on, so only
install code you trust.

**Claude Code.** Install the skill once:

```text
/plugin install ledmatrix-plugin-dev --marketplace ChuckBuilds/ledmatrix-plugins
```

Then ask, for example, "make a LEDMatrix plugin that shows the tide at my beach".
It is already active if you open Claude Code inside a clone of this repository.

Prefer to write it yourself? Create a working plugin from the same template with
the command in [CONTRIBUTING.md](./CONTRIBUTING.md#adding-a-new-plugin).

### Required Files

Your plugin repository must contain:
- **`manifest.json`** — Plugin metadata (required)
- **Entry point file** — Python file with your plugin class (default: `manager.py`)
- **Plugin class** — Must inherit from `BasePlugin` and implement `update()` and `display()`

Optional but recommended:
- `requirements.txt` — Python dependencies
- `config_schema.json` — Configuration validation schema (JSON Schema Draft-7)
- `README.md` — User documentation

### Manifest Requirements

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique plugin identifier |
| `name` | string | Human-readable name |
| `version` | string | Semver, e.g. `1.0.0` |
| `author` | string | Plugin author |
| `entry_point` | string | Python file holding the plugin class, e.g. `manager.py` |
| `class_name` | string | Plugin class name (must match class in entry point) |
| `compatible_versions` | array | LEDMatrix version constraints, e.g. `[">=2.0.0"]` |
| `display_modes` | array | Display mode names |

See the [manifest schema](https://github.com/ChuckBuilds/LEDMatrix/blob/main/schema/manifest_schema.json) for complete field reference.

### Getting Started

1. Read the [Plugin Development Guide](./docs/plugin-development/) in this repo —
   anatomy, the core API, advanced features (live priority, dynamic duration,
   high-FPS scrolling, Vegas mode), styling/skins, adaptive layout, and the
   testing/CI workflow
2. Create your plugin from the [starter template](./CONTRIBUTING.md#adding-a-new-plugin)
3. Test without hardware: run the LEDMatrix dev preview server
   (`python3 scripts/dev_server.py` from the LEDMatrix repo, then open
   `http://localhost:5001`) — see
   [`docs/DEV_PREVIEW.md`](https://github.com/ChuckBuilds/LEDMatrix/blob/main/docs/DEV_PREVIEW.md).
   Or run the full display in emulator mode with
   `EMULATOR=true python3 run.py`.

### Submitting a Plugin

To add your plugin to the official registry:

1. Open a pull request, or an issue if the plugin stays in its own repository (see
   [SUBMISSION.md](./SUBMISSION.md)). Questions: [Discord](https://discord.gg/RdrC37rEag)
2. Include: repository URL, description, screenshots/video
3. After review, your plugin will be added to the registry

See [SUBMISSION.md](SUBMISSION.md) for full guidelines.

---

## License

GNU General Public License v3.0 — see [LICENSE](LICENSE) for details.

---

## Support & Community

- **Discord**: [Join the community](https://discord.gg/RdrC37rEag)
- **Issues**: [Report plugin issues](https://github.com/ChuckBuilds/ledmatrix-plugins/issues)
- **Security**: see [SECURITY.md](SECURITY.md) — please don't open
  public issues for vulnerabilities
- **Contributing**: see [CONTRIBUTING.md](CONTRIBUTING.md) for the dev
  setup and PR flow, or [SUBMISSION.md](SUBMISSION.md) for adding a
  brand-new plugin
- **LEDMatrix**: [Main repository](https://github.com/ChuckBuilds/LEDMatrix)

### Connect with ChuckBuilds

- **YouTube**: [@ChuckBuilds](https://www.youtube.com/@ChuckBuilds)
- **Instagram**: [@ChuckBuilds](https://www.instagram.com/ChuckBuilds/)
- **Support the Project**:
  - [GitHub Sponsorship](https://github.com/sponsors/ChuckBuilds)
  - [Buy Me a Coffee](https://buymeacoffee.com/chuckbuilds)
  - [Ko-fi](https://ko-fi.com/chuckbuilds/)

---

> **Note**: Plugins are actively developed. Report bugs or feature requests on the [issues page](https://github.com/ChuckBuilds/ledmatrix-plugins/issues).
