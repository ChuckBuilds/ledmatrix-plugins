# __PLUGIN_NAME__

__DESCRIPTION__

Needs LEDMatrix 3.8.0 or newer. No API key required.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `enabled` | `false` | Show this plugin in the rotation |
| `repo` | `ChuckBuilds/LEDMatrix` | GitHub repository to show, as `owner/name` |
| `display_duration` | `15` | Seconds on screen each time it comes round |
| `update_interval` | `1800` | Seconds between data refreshes (advanced) |
| `customization` | | Font, size, color, position, alignment and visibility of each text element |

Text is sized to fit the panel until you choose a font or size yourself.

## When something is wrong

- **The screen never appears:** there is no data yet. Check the repository name
  and the plugin's log lines in the web UI. It tries again every minute.
- **The numbers are old:** after a failed refresh the last good data stays up
  for at most a day.

## Development

Built from the LEDMatrix plugin starter. See the
[plugin guide](https://github.com/ChuckBuilds/ledmatrix-plugins/tree/main/docs/plugin-development).
