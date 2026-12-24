# Latest Earthquake

Shows the most recent big earthquake anywhere in the world: its magnitude, the
country or region, the nearest town, and how long ago it was.

![Magnitude 7.1, Japan, E of Hokkaido, 2 hours ago, on a 128x32 panel](../../docs/assets/latest-earthquake/hero.png)

Needs LEDMatrix 3.8.0 or newer. No API key required. Designed for 128x32; it
adapts to other sizes, and a 64x32 panel leaves out the nearest town.

It also works in the scrolling ticker (Vegas mode), as a compact card with the
number and the text side by side.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `false` | Show this plugin in the rotation |
| `min_magnitude` | `6.0` | Only show earthquakes at least this strong (4.5 to 8) |
| `display_duration` | `15` | Seconds on screen each time it comes round |
| `update_interval` | `300` | Seconds between checks for a new earthquake (advanced) |
| `customization` | | Font, size, color, position, alignment and visibility of each text element |

Text is sized to fit the panel until you choose a font or size yourself.

## Good to know

- "SSE of Tobelo" is a direction only. The earthquake can be a long way from the
  town; the distance is left out to keep the text readable.
- After 60 days the screen shows the date (UTC) instead of "days ago".
- USGS often revises a magnitude in the first hours, so the number can change.
- This is not a warning system. Reports arrive minutes after the shaking.

## When something is wrong

- **The screen never appears:** there is no data yet. Check the Pi's internet
  connection and the plugin's log lines in the web UI. It tries again every minute.
- **It looks out of date:** after a failed refresh the last good data stays up
  for at most a day.

## Data

[U.S. Geological Survey](https://earthquake.usgs.gov/earthquakes/feed/): the
"M4.5+, past 7 days" feed, and one search when that week had nothing big enough.
