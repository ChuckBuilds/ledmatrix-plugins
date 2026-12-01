# WoW: Forever Characters

Your World of Warcraft: Forever characters on an LED matrix: animated
character cards with a class emblem and faction banner, level, XP with rested
XP, gold and a blinking mail icon; a rested-XP tracker that keeps filling while
you're offline; a Field of Honor PvP tracker; reputations, professions, gear,
Legacy Points and a roster leaderboard. When a character dings, ranks up, hits
Exalted, gets mail or is fully rested, the board throws a celebration.

![WoW: Forever character card](../../docs/assets/wow-forever/hero.png)

**Official icons.** Class emblems are Blizzard's own class icons, and the gear
screen shows the real icon of each worn item. Your Pi downloads them from
Blizzard's own public icon server (no Battle.net keys needed) and keeps them in
its cache; none of Blizzard's artwork is bundled with the plugin. Until an
icon has been downloaded (offline on first start, or **Official icons** turned
off under advanced settings), a drawn stand-in takes its place; the
screenshots in this README use those stand-ins.

Faction crests, rank insignia and the small icons (coins, envelope, anvil...)
are original vector art drawn for this plugin and rendered anti-aliased at
each panel's size. Text uses proportional, mixed-case bitmap fonts from the
public-domain X11 misc-fixed set.

## The screens

![Every screen](../../docs/assets/wow-forever/screens.png)

| Screen | What it shows |
|--------|---------------|
| **Character card** | Faction banner and shield, class glyph with rising embers, name and surname in the class colour, guild, race and class, a level that counts up, the XP bar (purple XP, blue rested XP), gold, item level, mail, honor and PvP rank. At level 60 the bar turns gold with a foil sweep. Wide panels add a stats panel. |
| **Rested XP** | How much rested XP each character has banked, as a share of the level, with bubbles, the pool against its 150% cap, and "full in 3D 10H". The figure is projected from logout time: 5% of a level per 8 hours at an inn (a quarter of that outdoors), boosted by your *Well Rested* Legacy rank. |
| **Field of Honor** | With the companion: rank insignia (an original design: chevrons, then shields, then crowned shields), rank name, honor counting up toward the 25,000 cap, weekly rank-point progress, the season's 10 week pips with Legacy weeks 4, 7 and 10 highlighted, and the time left in the season. With the API alone: lifetime honorable kills, your battleground win-loss record with a win bar, and your most-played battlegrounds. |
| **Reputation** | Faction standings with bars coloured Hated to Exalted, and sparkles at Exalted. Shows your watchlist, else the faction you watch in game, else the best standings. |
| **Professions** | Skill bars toward each cap (off by default). |
| **Gear** | Gems counting the green, blue and purple items you're wearing, the most worn pieces by slot and name with durability bars (flashing below 25%), item level and free bag slots when the companion reports them. |
| **Mailbox** | An envelope opens and lists who has mail, how much, and when the oldest expires (red under 3 days). |
| **Roster** | Every character ranked by level, item level, gold, PvP rank or rested XP. |
| **Legacy** | Account Legacy Points out of 65, and each character's spent points out of 16 (off by default). |
| **Celebrations** | DING!, MAX LEVEL!, RANK UP!, EXALTED!, NEW MAIL! and FULLY RESTED, each with a sunburst, confetti or sparkles. They interrupt the rotation (live priority) unless you turn that off. |
| **Vegas ticker** | One compact card per character: emblem, name, level, race and class, mail, gold, rested %, rank and the XP bar. |

## Where the data comes from

Blizzard's Battle.net API doesn't carry everything a player wants on the
board, so the plugin reads from two sources. Either works alone; together they
fill every screen.

| | Battle.net profile API | LEDForeverSync companion addon |
|---|---|---|
| Name, surname, faction, race, class, level | yes | yes |
| Guild, item level, reputations, professions | yes | yes |
| Gear quality mix, achievement points | yes | - |
| **XP within the level** | estimated (see below) | yes |
| **Rested XP, resting** | - | yes |
| **Gold, mail** | - | yes (gold and mail expiry also come from TradeSkillMaster) |
| **Honor, PvP rank, rank points** | rank only | yes |
| Honorable kills, battleground record | yes | kills only |
| Durability, bag space, zone | durability, most worn items | yes |
| Last played | last login | logout time |
| Updates | every 15 min, lags a few minutes | on logout or `/reload` |

**XP without the addon.** The profile's `experience` is XP into the current
level; the plugin pairs it with the level sizes of the original Classic
client to draw the XP bar. The addon's own numbers replace the estimate
whenever they're available.

**About the Forever API.** Blizzard hasn't documented a WoW: Forever API. As
of November 2026 players have mapped it by probing: the namespace is
`profile-forever-us` (or `-eu`, `-tw`), and characters are looked up without a
realm as `/profile/wow/character/{name}-{surname}`. A character appears there
from level 10, after logging out. The profile, equipment, reputations,
professions and PvP summary all answer; the equipment carries no item levels.
If a sub-resource stops answering, the plugin remembers that for a day and
fills the gap from the companion. If Blizzard changes the API, the screens keep
showing the last good data.

## Setting it up

Three steps, no accounts or keys:

### 1. Install this plugin

Install **WoW: Forever Characters** from the plugin store in the LEDMatrix web
UI. That's all the configuration it needs: the panel shows **Pair your PC**
with a six-digit code and this Pi's address.

### 2. Install the LEDForeverSync addon

1. Install **LEDForeverSync**:
   - **WowUp**: pick your WoW Forever installation, then *Get Addons → Install
     from URL* and paste `https://github.com/ChuckBuilds/LEDForeverSync`.
   - **CurseForge / Wago**: search for *LED Forever Sync* (once it's listed).
   - **By hand**: unzip the release into `_forever_/Interface/AddOns/`.
2. Log in to each character once. Type `/lfs` to see what it saved. Data is
   written to disk when you log out or `/reload`.

### 3. Install the LEDForeverSync app on your gaming PC

Download it from the
[LEDForeverSync releases](https://github.com/ChuckBuilds/LEDForeverSync/releases).
It finds your WoW folder and this Pi by itself; type the code from the panel
once. (The app's **Show code on the panel** button brings the code back if the
panel has moved on.) From then on it runs in the tray and sends your data a
few seconds after every logout or `/reload`. Characters appear on their own;
no need to list them.

To connect a second PC, install the app there too and press **Show code on
the panel**.

### Optional: Battle.net API keys

Not needed with the app. Keys let the plugin show characters straight from
Blizzard (no addon, level 10+, updated a few minutes after logout) and add
achievement points and gear quality.

1. Sign in at [develop.battle.net](https://develop.battle.net/) and open
   **API Access**, then **Create Client**. Any name works; use
   `http://localhost` as the redirect URL; it isn't used.
2. Copy the **Client ID** and **Client Secret** into this plugin's
   **Battle.net API** settings in the LEDMatrix web UI. They're stored in
   `config_secrets.json`, not in the main config.
3. Pick your **Region** and add your characters under **Characters** (first
   name + surname, e.g. `Thrak` / `Ironhide`).

How it works: the app posts the addon's SavedVariables file (and
TradeSkillMaster's, if you have it) to a small server this plugin runs on
port 5771. The Pi reads the files with its own small Lua reader and never
executes them. See [Privacy and security](#privacy-and-security) for the
details.

#### Advanced: MQTT or a copied file

If you'd rather not run the app, the Python sync agent in `companion/` does
the same job over MQTT or `scp` (Python 3.8+, no install needed; keep it in
the plugin's `companion/` folder, as it uses the plugin's reader):

```bash
# see what it found (also reads TradeSkillMaster if you have it)
python3 wowf_sync.py --once --print

# MQTT: set Transport to MQTT with the same broker
pip install paho-mqtt        # or have mosquitto_pub installed
python3 wowf_sync.py --mqtt-host 192.168.1.10

# No broker? Copy a file to the Pi over SSH (key login), and set
# Transport to "File on this Pi" with the same path
python3 wowf_sync.py --scp ledpi@ledpi.local:/home/ledpi/wow-forever/state.json
```

On Linux, `wowf-sync.service` and `wowf-sync.env.example` run it as a
systemd user service (install steps are at the top of the unit file). The
agent finds the `WTF` folder on its own (standard installs, Proton/Steam
prefixes, macOS), reads every account folder, and resends every 30 minutes
so a restarted broker still has the data.

## Panel sizes

![Panel sizes](../../docs/assets/wow-forever/panel-sizes.png)

Every screen has a 32-row and a 64-row design, each tuned for narrow (64),
normal (128) and wide (192+) panels. Wide panels pair two characters side by
side or add a stats panel, and lists run in two columns. Larger panels
(256x128 and up) draw the 128x64 design at 2x, and spare rows get a title band
and a "synced 5m ago" status band.

## Settings

| Setting | Default | What it does |
|---------|---------|--------------|
| `region` | `us` | Battle.net region |
| `battlenet.client_id` / `client_secret` | blank | API client from develop.battle.net (secrets) |
| `characters` | empty | Name, surname, optional nickname, and Show, in display order |
| `auto_discover` | on | Also show characters the companion has seen |
| `min_level` | 1 | Hide characters below this level |
| `fields.*` | mostly on | Turn level, XP, rested, honor, rank, rank points, gold, mail, guild, item level, ruleset, reputation, professions, durability, zone (off), Legacy, race/class on or off everywhere |
| `screens.<screen>.enabled` / `duration` | on (professions, legacy off) | Each screen; duration 0 = one character every `item_seconds` |
| `screens.pvp.season_start` | blank | First day of the PvP season (YYYY-MM-DD) for the week pips and countdown |
| `screens.pvp.weekly_rank_point_cap` | 0 | Weekly cap if the addon doesn't report one |
| `screens.reputation.watchlist` | empty | Factions to show, in order |
| `screens.roster.sort_by` | `level` | level, item_level, gold, honor or rested |
| `screens.mail.show_when_empty` | off | Show the mailbox even with no mail |
| `alerts.*` | on | Celebrations, live priority, and each kind; `duration` 8 s |
| `rested.well_rested_rank` | 0 | Your *Well Rested* Legacy perk rank (0-5) |
| `companion.transport` | `app` | `app` (LEDForeverSync app), `mqtt`, `file` or `off` |
| `companion.mqtt_*` | | Broker host, port, username, password (secret), topic, TLS |
| `companion.file_path` | blank | JSON file the agent copies to the Pi |
| `companion.stale_hours` | 48 | Status band turns orange when data is older |
| `update_interval` | 900 | Seconds between API refreshes |
| `item_seconds` | 7 | Seconds per character on a screen |
| `vegas_mode` | `scroll` | `scroll`, `fixed` or `static` |
| `advanced.*` | | Animations, FPS, request timeout, official icons (on), ticker title |

## Troubleshooting

- **"No data yet for ..."**: the API only lists a character from level 10,
  after a logout. Check the spelling of the name and surname, or rely on the
  companion.
- **Level shows "?"**: only TradeSkillMaster data was found (gold, class,
  professions). Install the addon and the app.
- **Rested XP never moves**: the companion data is old. Rested XP is
  projected from the last logout, so log out (or `/reload`) once with the
  addon installed.
- **The app can't find the Pi**: type the address shown at the bottom of the
  pairing card (e.g. `192.168.1.40`). If the panel says **PORT BUSY**,
  change **App port** under the advanced companion settings and use the new
  port in the app.
- **"Wait a minute" instead of a code**: five wrong codes were typed; a new
  code appears after a minute.
- **Nothing arrives over MQTT**: run `wowf_sync.py --once --print -v` to check
  what's sent, and `mosquitto_sub -t ledmatrix/wow-forever/state -v` to see
  whether it reached the broker. The plugin logs "Companion data: N
  character(s)" when it gets a message.

## Privacy and security

What a reviewer should know, with pointers into the code:

- **Network service.** With the app transport (the default), the plugin
  listens on port 5771 on your home network (`wowf_receiver.py`; its
  docstring has the full threat model). Anyone on the network can reach it;
  only someone who can see the panel can pair:
  - a six-digit code is accepted only while it's on the panel, and five wrong
    codes replace it and pause pairing, each pause twice as long (up to an
    hour);
  - the app receives a random token; the Pi stores only its SHA-256;
  - requests from web browsers (any `Origin` header) are refused, so a web
    page can't reach the port;
  - unpaired requests are limited to 4 KB, paired uploads to 4 MB (8 MB
    unzipped), and at most 8 requests are served at once.
- **What a paired PC can do:** send character data for the panel to show.
  The files are read as data by a reader that executes nothing, in time
  proportional to their size, with nesting capped (`wowf_savedvars.py`).
  Every field is type-checked and length-capped before use
  (`normalize_companion` in `wowf_model.py`).
- **Plain HTTP.** A home network can't check a certificate for the Pi, so
  traffic isn't encrypted: someone watching the network could read WoW
  character data and the device token. Neither is a password; the token only
  lets its holder send character data to this display.
- **Internet access:** only Blizzard, and only for icons and (if you add keys)
  the profile API (`wowf_api.py`). Battle.net keys go only to Blizzard's login
  server and are stored in `config_secrets.json`. Icons are downloaded onto
  your Pi; none are bundled.
- **No personal data in this repo:** test fixtures and screenshots use
  invented characters.

## Development

```bash
# From a LEDMatrix core checkout: every screen at every harness size, compared to the goldens
python scripts/check_plugin.py --plugin wow-forever --plugin-dir /path/to/ledmatrix-plugins/plugins

# From this repo: the plugin's own tests
python scripts/run_plugin_tests.py wow-forever --core /path/to/LEDMatrix

# README screenshots
python scripts/render_docs_assets.py --plugin wow-forever --core-repo /path/to/LEDMatrix
```

The fixtures use four invented characters (an orc warrior, a troll mage, a
tauren druid and a human paladin) in the companion cache, a Battle.net
profile for one of them, and `forever_live`: real `profile-forever-us`
responses with the name, ids and guild replaced. Nothing in them is a real
player.
