# On Air Light

A retro broadcast tally light for your LED matrix. Publish a single MQTT message to take over the display with a bold "ON AIR" sign — it holds until you send the off command, so it works as a persistent do-not-disturb signal during calls, recordings, or livestreams. Text, text color, and background color are all customizable.

![The ON AIR sign on a 128x32 panel: white PressStart2P lettering filling a
broadcast-red field](../../docs/assets/on-air/hero.png)

*Every image in this README is real plugin output, rendered at the true panel
size and scaled up so the pixels stay pixels.*

---

## Table of Contents

1. [How It Works](#how-it-works)
2. [Quick Start](#quick-start)
3. [Plugin Configuration](#plugin-configuration)
4. [MQTT Payload Reference](#mqtt-payload-reference)
5. [Home Assistant Setup](#home-assistant-setup)
   - [Step 1 — MQTT Integration](#step-1--mqtt-integration)
   - [Step 2 — Create the Switch Entity](#step-2--create-the-switch-entity)
   - [Step 3 — Add to Your Dashboard](#step-3--add-to-your-dashboard)
   - [Step 4 — Automate It](#step-4--automate-it)
6. [Advanced: Custom Labels and Colors](#advanced-custom-labels-and-colors)
7. [Advanced: Multiple States](#advanced-multiple-states)
8. [Testing Without Home Assistant](#testing-without-home-assistant)
9. [Troubleshooting](#troubleshooting)

---

## How It Works

```text
Home Assistant  ──MQTT──►  ledmatrix/on-air/set   ──►  LED matrix lights up
LED matrix      ──MQTT──►  ledmatrix/on-air/state  ──►  Home Assistant tracks state
```

The plugin subscribes to a **command topic** and publishes back to a **state topic**. When it receives `ON`, it pins the display indefinitely — overriding whatever else is rotating — until it receives `OFF`. Home Assistant reads the state topic so its switch entity stays in sync even if you turn it off from the command line.

---

## Quick Start

1. **Install the plugin** from the LEDMatrix plugin store and navigate to its configuration tab.
2. **Set your MQTT broker host** (typically your Home Assistant IP or `homeassistant.local`).
3. **Save** — the plugin immediately connects and subscribes.
4. **Test with a quick publish:**

```bash
mosquitto_pub -h <your-broker-ip> -t ledmatrix/on-air/set -m ON
mosquitto_pub -h <your-broker-ip> -t ledmatrix/on-air/set -m OFF
```

---

## Plugin Configuration

Settings are edited in the plugin's tab in the LEDMatrix web UI. **Field** is the
label shown there; **Key** is the same setting as it appears in
`config/config.json` under `on-air`, which is what you need when editing the file
directly. The full schema is [`config_schema.json`](config_schema.json).

| Field | Key | Default | Description |
|---|---|---|---|
| *(header toggle)* | `enabled` | `true` | Master switch, shown as the toggle in the tab header rather than a field in the form. |
| **Sign Text** | `default_label` | `ON AIR` | Text shown when activated (up to 32 characters). Overridable per-message via JSON. |
| **Text Color** | `text_color` | `[255, 255, 255]` | RGB color of the sign text. |
| **Background Color** | `background_color` | `[200, 10, 10]` | RGB background color — broadcast red by default. |
| **Font** | `font_path` | *(blank)* | Path to a TTF font relative to the LEDMatrix root (e.g. `assets/fonts/PressStart2P-Regular.ttf`). Blank auto-selects one from the LEDMatrix assets folder, sized to 80% of display height. |
| **Font Size (px)** | `font_size` | `0` | Font height in pixels when a custom Font is set (`0` uses 8 px). Without a Font, the auto-selected font is sized to 80% of display height and this setting is ignored. |
| **MQTT Broker Host** | `mqtt_host` | `localhost` | IP or hostname of your MQTT broker. |
| **MQTT Port** | `mqtt_port` | `1883` | Broker port. TLS is not supported, so use a plain (non-TLS) listener. |
| **MQTT Username** | `mqtt_username` | *(blank)* | Leave blank if no auth required. |
| **MQTT Password** | `mqtt_password` | *(blank)* | Leave blank if no auth required. Marked secret, so the web UI masks it. |
| **Command Topic** | `command_topic` | `ledmatrix/on-air/set` | Topic the plugin **subscribes** to (publish `ON`/`OFF` or JSON). |
| **State Topic** | `state_topic` | `ledmatrix/on-air/state` | Topic the plugin **publishes** to after each state change. |
| **Enable Home Assistant Auto-Discovery** | `ha_discovery` | `true` | Announce to HA via MQTT discovery so it auto-creates the device (switch, label sensor, connectivity) — no `configuration.yaml` needed. |
| **HA Discovery Prefix** | `discovery_prefix` | `homeassistant` | MQTT topic prefix your HA MQTT integration listens on. |
| **Device Name in Home Assistant** | `device_name` | `LED Matrix — On Air` | How the device appears under Settings → Devices & Services → MQTT. |
| **Display Duration (seconds)** | `display_duration` | `5` | How long the sign stays on screen each rotation cycle while active (1–60). |

```json
{
  "on-air": {
    "enabled": true,
    "default_label": "ON AIR",
    "background_color": [200, 10, 10],
    "mqtt_host": "homeassistant.local"
  }
}
```

### What the two states look like

![The sign on and off](../../docs/assets/on-air/on-off.png)

**ON** pins the display: the sign holds the panel and your other plugins do not
get a turn until an off command arrives. **OFF** renders a plain black frame
rather than dropping out of the rotation — the display duration cycles past it
almost instantly, and it avoids the display controller briefly falling back to
its "Initializing" screen while the stop request is processed.

### Sizing

The sign auto-sizes: the font is loaded at 80% of the panel height, then scaled
down if the text would be wider than 95% of the panel. A longer label therefore
comes out smaller rather than clipped.

![The same sign on four panel sizes](../../docs/assets/on-air/panel-sizes.png)

---

## MQTT Payload Reference

The plugin is flexible about what it accepts on the command topic.

### Simple strings

```
ON      off     1       0       true    false
```
Case-insensitive. Any of these work.

### JSON — state only

```json
{"state": "on"}
{"state": "off"}
```

### JSON — state + custom label

```json
{"state": "on", "label": "RECORDING"}
{"state": "on", "label": "IN MEETING"}
{"state": "on", "label": "LIVE"}
```

The label replaces the sign text entirely — "ON AIR" is not kept as a header, and the label is not truncated. It is drawn on its own, centred, at whatever size fits the panel, so a long label simply comes out smaller. It lasts until the next command; an `ON` with no label restores the configured **Sign Text**.

### JSON — state + label + color

```json
{"state": "on", "label": "IN MEETING", "bg": [255, 140, 0]}
{"state": "on", "label": "RECORDING",  "bg": [200, 10, 10]}
{"state": "on", "label": "LIVE",       "bg": [255, 0, 80], "color": [255, 255, 255]}
```

`bg` (or `background_color`) sets the sign's background — the dominant color of the display — and `color` (or `text_color`) sets the text. Both are `[R, G, B]`. Good background presets:

| Situation | Background |
|---|---|
| Recording / On Air | `[200, 10, 10]` — broadcast red |
| In a meeting / call | `[255, 140, 0]` — amber |
| Livestreaming | `[255, 0, 80]` — hot pink |
| Do Not Disturb | `[180, 0, 180]` — purple |

![The four background presets](../../docs/assets/on-air/presets.png)

> **`bg` sets the sign; `color` sets only the lettering.** They are easy to mix
> up, and the result is very different:
>
> ![The same label sent with color versus bg](../../docs/assets/on-air/color-vs-bg.png)
>
> If you want an amber sign, send `bg`. Sending `color` leaves the background at
> its configured red and just tints the text.

---

## Home Assistant Setup

### Step 1 — MQTT Integration

If you haven't already set up the MQTT integration in Home Assistant:

1. Go to **Settings → Devices & Services → Add Integration**
2. Search for **MQTT** and click it
3. Enter your broker details (host, port, credentials)
4. Click **Submit**

> If you're running the Mosquitto broker add-on, it's already installed at `core-mosquitto`. HA auto-discovers it and fills in the connection details for you.

---

### Step 2 — Create the Switch Entity

Add the following to your `configuration.yaml` (or `packages/on_air.yaml` if you use packages):

```yaml
mqtt:
  switch:
    - name: "LED On Air"
      unique_id: ledmatrix_on_air
      icon: mdi:broadcast
      command_topic: "ledmatrix/on-air/set"
      state_topic: "ledmatrix/on-air/state"
      payload_on: "ON"
      payload_off: "OFF"
      state_on: "ON"
      state_off: "OFF"
      retain: false
      optimistic: false
```

After saving and reloading your config (`Developer Tools → YAML → Reload`), the entity `switch.led_on_air` appears in Home Assistant.

> **`retain: false`** — The plugin publishes its own state back so HA always has the current value. Retained commands could cause the display to re-activate after a restart if you're not careful.

> **`optimistic: false`** — HA waits for the state topic echo before updating its own state, keeping it in sync even if the matrix is unreachable.

---

### Step 3 — Add to Your Dashboard

The simplest dashboard card:

```yaml
type: button
entity: switch.led_on_air
name: On Air
icon: mdi:broadcast
tap_action:
  action: toggle
hold_action:
  action: more-info
show_state: true
```

Or a toggle card that shows red when active:

```yaml
type: tile
entity: switch.led_on_air
name: On Air Light
icon: mdi:record-circle
color: red
```

---

### Step 4 — Automate It

#### Turn on when a calendar event starts

```yaml
alias: "On Air — Calendar"
description: "Light up the matrix when a Work Focus block starts"
trigger:
  - platform: calendar
    event: start
    entity_id: calendar.work
    offset: "0:00:00"
condition:
  - condition: template
    value_template: >
      {{ 'focus' in trigger.calendar_event.summary | lower
         or 'meeting' in trigger.calendar_event.summary | lower }}
action:
  - service: mqtt.publish
    data:
      topic: ledmatrix/on-air/set
      payload: '{"state": "on", "label": "IN MEETING"}'
  - wait_for_trigger:
      - platform: calendar
        event: end
        entity_id: calendar.work
  - service: mqtt.publish
    data:
      topic: ledmatrix/on-air/set
      payload: "OFF"
```

---

#### Turn on when a Teams / Zoom call is active

If you have the [Home Assistant Companion App](https://companion.home-assistant.io/) on your Mac or PC, it can expose sensors for active call status:

```yaml
alias: "On Air — On a call"
trigger:
  - platform: state
    entity_id: sensor.macbook_active_app    # or your call sensor
    to: "zoom.us"
  - platform: state
    entity_id: binary_sensor.teams_call_active
    to: "on"
action:
  - service: mqtt.publish
    data:
      topic: ledmatrix/on-air/set
      payload: '{"state": "on", "label": "ON A CALL"}'

---

alias: "Off Air — Call ended"
trigger:
  - platform: state
    entity_id: sensor.macbook_active_app
    from: "zoom.us"
  - platform: state
    entity_id: binary_sensor.teams_call_active
    to: "off"
action:
  - service: mqtt.publish
    data:
      topic: ledmatrix/on-air/set
      payload: "OFF"
```

---

#### Turn on from a physical button

If you have a Zigbee or Z-Wave button paired with HA:

```yaml
alias: "On Air — Button toggle"
trigger:
  - platform: device
    domain: mqtt
    device_id: <your_button_device_id>
    type: action
    subtype: single
action:
  - service: switch.toggle
    target:
      entity_id: switch.led_on_air
```

---

#### Activate with a custom label from a script

Create a script you can call from automations or the UI with a selectable mode:

```yaml
# scripts.yaml
led_on_air:
  alias: "Set LED On Air"
  fields:
    mode:
      description: "What to show (ON AIR, RECORDING, IN MEETING, LIVE)"
      default: "ON AIR"
      selector:
        select:
          options:
            - "ON AIR"
            - "RECORDING"
            - "IN MEETING"
            - "LIVE"
  sequence:
    - service: mqtt.publish
      data:
        topic: ledmatrix/on-air/set
        payload: >
          {"state": "on", "label": "{{ mode }}"}
```

Call it from a dashboard button or another automation:

```yaml
action:
  - service: script.led_on_air
    data:
      mode: "RECORDING"
```

---

## Advanced: Custom Labels and Colors

Map situations to colors in a single automation using `choose`:

```yaml
alias: "On Air — Context-aware"
trigger:
  - platform: state
    entity_id: input_select.work_mode
action:
  - service: mqtt.publish
    data:
      topic: ledmatrix/on-air/set
      payload: >
        {% set mode = trigger.to_state.state %}
        {% if mode == 'Recording' %}
          {"state": "on", "label": "RECORDING", "bg": [255, 20, 20]}
        {% elif mode == 'Meeting' %}
          {"state": "on", "label": "IN MEETING", "bg": [255, 140, 0]}
        {% elif mode == 'Livestream' %}
          {"state": "on", "label": "LIVE", "bg": [255, 0, 80]}
        {% elif mode == 'Focus' %}
          {"state": "on", "label": "DO NOT DISTURB", "bg": [180, 0, 180]}
        {% else %}
          OFF
        {% endif %}
```

---

## Advanced: Multiple States

You can drive multiple on-air states from a single `input_select` helper:

1. **Create a helper:** Settings → Helpers → Add Helper → Dropdown  
   Name: `Studio Mode`  
   Options: `Off`, `On Air`, `Recording`, `In Meeting`, `Live`

2. **Add a tile card to your dashboard:**

```yaml
type: tile
entity: input_select.studio_mode
name: Studio Mode
```

3. **Wire the automation:**

```yaml
alias: "Studio Mode → LED Matrix"
trigger:
  - platform: state
    entity_id: input_select.studio_mode
action:
  - service: mqtt.publish
    data:
      topic: ledmatrix/on-air/set
      payload: >
        {% set s = states('input_select.studio_mode') %}
        {% if s == 'Off' %}
          OFF
        {% elif s == 'On Air' %}
          {"state": "on", "label": "ON AIR", "bg": [255, 20, 20]}
        {% elif s == 'Recording' %}
          {"state": "on", "label": "RECORDING", "bg": [255, 20, 20]}
        {% elif s == 'In Meeting' %}
          {"state": "on", "label": "IN MEETING", "bg": [255, 140, 0]}
        {% elif s == 'Live' %}
          {"state": "on", "label": "LIVE", "bg": [255, 0, 80]}
        {% endif %}
```

Now one dropdown controls the whole thing from your dashboard or from any automation.

---

## Testing Without Home Assistant

You can test everything with just `mosquitto-clients`:

```bash
# Install if needed
brew install mosquitto          # macOS
sudo apt install mosquitto-clients   # Debian/Ubuntu

# Turn on
mosquitto_pub -h <broker-ip> -t ledmatrix/on-air/set -m ON

# Turn on with a label
mosquitto_pub -h <broker-ip> -t ledmatrix/on-air/set \
  -m '{"state": "on", "label": "RECORDING"}'

# Turn on with label + amber color
mosquitto_pub -h <broker-ip> -t ledmatrix/on-air/set \
  -m '{"state": "on", "label": "IN MEETING", "bg": [255, 140, 0]}'

# Watch state feedback in another terminal
mosquitto_sub -h <broker-ip> -t ledmatrix/on-air/state

# Turn off
mosquitto_pub -h <broker-ip> -t ledmatrix/on-air/set -m OFF
```

---

## Troubleshooting

### Display doesn't activate when I send ON

1. **Check the plugin is installed and enabled** in the LEDMatrix plugin manager.
2. **Verify the broker host** — open the plugin config and confirm it matches your MQTT broker's IP or hostname.
3. **Check LEDMatrix logs:**
   ```bash
   ssh <user>@<your-matrix-ip> 'sudo journalctl -u ledmatrix -f'
   ```
   You should see `[on-air] MQTT connected — subscribed to ledmatrix/on-air/set` on startup.
4. **Check the broker is reachable** from the matrix device with a quick ping.

### The HA switch shows "Unavailable"

- Confirm you reloaded your config after adding the `mqtt: switch:` block.
- Check the state topic: the plugin publishes its current state (and availability) every time it connects to the broker, so the switch should show `OFF` shortly after LEDMatrix starts. If it does not, the plugin is not reaching the broker.

### HA switch state doesn't update after sending OFF

- Make sure `optimistic: false` is set in your switch config — this tells HA to wait for the state topic echo rather than assuming the command worked.
- Confirm `state_topic` in the plugin config matches `state_topic` in your HA switch config.

### The display activates but goes away after a few minutes

- This should not happen with the default config (the plugin uses a pinned, indefinite on-demand request).
- If your LEDMatrix instance is restarting, the on-demand state won't survive a restart. Add a startup automation in HA to republish the current state on LEDMatrix boot.

### Retained ON payload keeps reactivating after restart

- Set `retain: false` in your HA switch config.
- Clear any retained messages on the command topic:
  ```bash
  mosquitto_pub -h <broker-ip> -t ledmatrix/on-air/set -r -n
  ```
