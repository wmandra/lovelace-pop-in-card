# Pop-in Card

[![CI](https://github.com/wmandra/lovelace-pop-in-card/actions/workflows/ci.yml/badge.svg)](https://github.com/wmandra/lovelace-pop-in-card/actions/workflows/ci.yml)

A section that holds named panels and slides one in when you ask for it. A panel is any card: a thermostat, a camera, a TV remote. It can pop in when you tap or hold a tile, or on its own when a trigger entity (a doorbell sensor, say) turns on.

- **Panels:** each has a name and a card. One panel can be the default, shown when nothing else is.
- **Slide:** a panel slides in over the default one and slides out again. A panel that has slid out is removed from the page, so a camera stream really stops.
- **Commands:** a tile asks for a panel by name with a browser event. It only affects the device you tapped on, so the wall tablet and a phone never change each other, and no helper entity is needed.
- **Triggers:** a panel can show itself when an entity has a state. Panels have priorities, so a doorbell outranks a person.

## Install

Copy `lovelace-pop-in-card.js` to `config/www/` and add it as a JavaScript module resource (`/local/lovelace-pop-in-card.js`), or add this repository to HACS as a custom repository in the dashboard category.

## Example

```yaml
type: custom:pop-in-card
default: climate
grid_options:
  columns: full
  rows: 7
panels:
  - name: climate
    card:
      type: thermostat
      entity: climate.main
  - name: camera
    priority: 10
    hold: 30
    trigger:
      entity: binary_sensor.front_door_active
    card:
      type: picture-entity
      entity: camera.front_door
  - name: remote
    priority: 2
    timeout: 120
    card:
      type: media-control
      entity: media_player.living_room
```

Put the card in its own section. Give it height with the layout options (`grid_options: rows`).

## Options

| Option | Default | What it does |
| --- | --- | --- |
| `panels` | required | The list of panels (below). |
| `default` | none | The name of the panel shown when nothing else is. With none, the card is empty until a panel pops in. |
| `id` | none | A name for this card. A command that carries an `id` only reaches the card with that id; a command without one reaches every pop-in card on the page. |
| `from` | `right` | The side panels slide in from: `right`, `left`, `top` or `bottom`. |
| `slide` | `350` | Slide time in milliseconds. |
| `command_timeout` | `0` | Seconds before a panel that a tap opened closes by itself. `0` (the default) keeps it until it is closed or tapped again. A panel can set its own (below). Only taps: a panel a trigger opened uses the panel's `timeout`. |
| `close_button` | `true` | Show a round close button on a panel that is not the default. |
| `panel_style` | none | CSS put on the outermost card of every panel that paints a background (see Panel style below). |
| `fill` | `true` | Stretch each panel's card to the full height of the section, so every panel is the same size. A card that draws its own frame (`ha-card`) also needs `height: 100%` in its card-mod, for example `ha-card { height: 100%; }`. |

### Conditions

`conditions` changes the card's own options while a screen condition holds, for example sliding in from the bottom on a phone:

```yaml
type: custom:pop-in-card
from: right
conditions:
  - condition: screen
    max_width: 767
    options:
      from: bottom
```

- **Condition:** `condition: screen` with `min_width`, `max_width` (pixels or a CSS length) and/or `media_query`. It follows the window live (resizing, rotating).
- **Options:** `from`, `slide`, `close_button`, `fill` and `panel_style`. Not `panels` or `default`. A mistake (unknown option, bad value) is reported when the card loads.
- **Several conditions:** every one that holds is applied in order, later ones win. `null` brings an option back to its default.
- When the settings change the card is rebuilt, so a panel that was shown by a command closes (a panel shown by a trigger comes back).

### Panels

| Option | Default | What it does |
| --- | --- | --- |
| `name` | required | The name a command or the `default` option uses. Must be unique. |
| `card` | required | Any card config. |
| `trigger` | none | Shows the panel while an entity matches (below). |
| `priority` | `0` | The higher number wins when several panels want to be shown. |
| `hold` | `0` | Seconds the panel stays after its trigger clears. |
| `timeout` | `0` | Seconds before a panel that a trigger or an event opened closes by itself (a tap uses `command_timeout`). A panel shown by a trigger counts from when its trigger entity last changed (so a trigger that started while the screen slept is not shown when it wakes); a panel shown by an event counts from the event. `0` keeps it until it is closed or its trigger clears. Panels triggered by an event or an event entity default to 30. |
| `command_timeout` | the card's | Seconds before this panel closes by itself when a tap opened it, instead of the card's `command_timeout`. Use it with `timeout: 0`, so a trigger keeps the panel for as long as it is on, while a tap still closes it. |
| `from` | the card's `from` | The side this panel slides in from (`right`, `left`, `top` or `bottom`). |
| `conditions` | none | Screen conditions that change this panel's `from` while they hold (below). |
| `preload` | `false` | Build this panel shortly after the card loads and keep it, hidden, so it appears at once (good for maps and graphs that take a while to draw). Its data stays live while hidden. Do not use it on camera panels: the stream would keep running. Ignored on the default panel and in the editor preview. |
| `style` | none | CSS for this panel only. It replaces `panel_style`. `none` (or an empty string) gives this panel no style. |

### Panel conditions

A panel can slide in from another side while a screen condition holds, so on a desktop every panel comes in from the right and on a phone only some come from the bottom:

```yaml
type: custom:pop-in-card
from: right
panels:
  - name: climate
    card: {...}
  - name: camera
    card: {...}
    conditions:
      - condition: screen
        max_width: 767
        options:
          from: bottom
```

- Same condition format as the card's `conditions` (`min_width`, `max_width`, `media_query`). A panel condition can set `from` (`null` gives back the card's `from`) and `style`.
- `style` in a condition is CSS properties, like the panel's `style`, and is added after the panel's style (or the card's `panel_style`) while the condition holds, so what it sets wins and the other properties stay. `none` or an empty style takes the style away while it holds; `null` goes back to the panel's own. Unlike `from`, it follows the window live, including on a panel that is already open.

```yaml
panels:
  - name: package
    style: margin-right: 15%;
    conditions:
      - condition: screen
        max_width: 767
        options:
          from: bottom
          style: margin-right: 0;
```
- It is checked when the panel is shown, and the panel leaves the way it came. Changing the window size does not move a panel that is already open, and it does not rebuild the card.

### Triggers

```yaml
trigger:
  entity: binary_sensor.front_door_active
  state: "on"          # default; a list also works
```

- `state` is a state or a list of states. With neither `state` nor `not_state` it means `on`.
- `not_state` matches any state that is not in the list (and is not `unavailable` or `unknown`).
- A panel shown by its trigger closes when the trigger clears, after its `hold`.
- Closing it with the close button keeps it closed until the trigger clears and fires again.
- With a `timeout`, a panel shown by its trigger closes after that many seconds even if the trigger is still on, and stays closed until the trigger clears and fires again. A panel that timed out does not start its `hold` when the trigger clears.
- `timeout` and `hold` count from the trigger entity's `last_changed`, so they stay correct when the page was asleep. They use the tablet's clock against the server's, so keep both clocks right (unverified: I have not tested with a skewed clock).

### Events and event entities

```yaml
trigger:
  event: doorbell_pressed     # a Home Assistant event type
  data:                       # optional: every key must match
    room: front
timeout: 20                   # default 30
```

- The panel shows when the event fires and closes after `timeout` seconds. A new event shows it again.
- The card only hears events while its page is connected. An event that fires while the tablet's screen is off is missed, and is never shown late. For a tablet, a sensor with a short pulse (a template sensor with `auto_off`) or an `event.*` entity is the more reliable trigger.
- An `event.*` entity works as a trigger with just `entity: event.front_door_ring`. Every new event counts as a new start, and an old one is not shown when the screen wakes. `timeout` defaults to 30.
- The page also re-checks when it becomes visible again, so a panel whose time ran out while the screen was off is gone at once.
- The card does not wake the screen. Use an automation for that (for example a Companion app `command_screen_on` notification), or leave the screen asleep.

## Visual editor

The editor has Id and Default panel at the top, then two collapsible groups: Appearance (show close, fill height) and Behavior (slide in from, slide time, close after a tap). Under Panels there is one tab per panel, named after the panel, each with its own visual card editor. Under the card editor, a panel has its name and, in a collapsible group, its trigger entity or event, the states it shows for, priority, hold and timeout, and a Loading group with the preload switch. The toolbar above the card editor switches to the code editor and moves, copies, cuts or deletes the panel. Panels follow the order of the tabs, which sets the slide direction. If Home Assistant's card editor is not available, the panels are one YAML list.

A panel also has **Slide in from** (or the card's setting), and the card and each panel have a **Conditions** panel: one box per screen condition with a width or a media query and the options it changes (the card's `from`, `slide`, `close_button`, `fill`, `command_timeout` and `panel_style`; a panel's `from` and `style`). The plus button starts a condition for screens up to 767 pixels wide that slides in from the bottom. Setting an option back to its default with `null` is YAML only. The card shows a sample in the card picker.

The preview in the editor dialog shows the panel of the tab you are on and follows tab changes, even when the card has no default panel. Cards on a dashboard are not affected.

## Commands

From a tile, use a `fire-dom-event` action (for example as a hold action). Home Assistant sends it to the page, and the card listens:

```yaml
hold_action:
  action: fire-dom-event
  pop_in:
    show: camera
```

`pop_in` takes one of:

| Key | What it does |
| --- | --- |
| `show: <name>` | Slides the panel in and keeps it until it is closed (or its `timeout`). |
| `hide: <name>` | Closes that panel. `hide: true` closes whichever panel is on top. |
| `toggle: <name>` | Shows the panel, or closes it if it is already showing. |
| `id: <id>` | Optional. Only the card with this id reacts. |

The same command can come from your own script as a browser event:

```js
window.dispatchEvent(new CustomEvent("pop-in-card-command", { detail: { show: "camera" } }));
```

A card element also has `show(name)` and `hide(name)` methods. The default panel cannot be closed.

## Direction

The order of `panels` sets the direction. Showing a panel further down the list slides it in over the current one. Showing one further up the list slides the current panel back out, and the earlier panel is already waiting underneath. Order the panels like the buttons that open them and it reads like paging. The default panel is the base: other panels slide in over it, and slide out to reveal it. It stays mounted, but is hidden once a panel has landed on top, so it cannot show through a see-through panel.

## Which panel is shown

1. A panel shown by a command, and any panel whose trigger is on (or still held), compete by `priority`. The highest wins. A command's panel wins a tie.
2. Give a panel the `priority` it deserves: a doorbell high, a remote that you tap yourself lower, so the doorbell takes over from it.
3. When none of them is left, the default panel is shown.

## Panel style

`panel_style` is a block of CSS properties that the card puts on the cards inside every panel, so a look such as a frosted background is written once. Write only the properties, as you would inside `ha-card { }`: no selector and no braces (a selector or braces are refused).

```yaml
type: custom:pop-in-card
panel_style: |
  background: rgba(20, 22, 26, 0.35);
  backdrop-filter: blur(18px);
  border: none;
  border-radius: 6px;
panels:
  - name: coffee
    card: ...
  - name: camera
    style: none        # no style on this panel
    card: ...
```

A panel's own `style` (also only properties) replaces `panel_style` for that panel; `none` or an empty string gives it no style.

Which card gets it: the card walks the cards inside each panel and styles the outermost `ha-card` that has a background of its own. A stack has no card of its own, so each card in it is styled; a `gap-card` is skipped; a stack-in-card has a card, so it is styled once and the cards inside it are left alone. A card with a transparent background (a wrapper made transparent with card-mod, say) is passed over and the cards inside it are looked at instead. If no card in the panel has a background (a graph card that paints nothing, say), the outermost card is styled anyway, and if the card's own stylesheet sets the same properties the style is applied over it.

card-mod on a card still wins where it sets the same property, and both apply where they do not. For example `margin-left` from card-mod on one card works together with the shared frost. For that to hold, do not use `!important` in `panel_style`: the CSS sits in a cascade layer, and an important rule in a layer would beat card-mod. The style is only added to cards that draw their `ha-card` in a shadow root (nearly all do), and a card that rebuilds its content gets it back.

## Styling

CSS variables (card-mod or a theme): `--pop-in-card-slide` (set from `slide`), `--pop-in-card-close-size`, `--pop-in-card-close-offset`, `--pop-in-card-close-color`, `--pop-in-card-close-background`, `--pop-in-card-close-border`.

## Not built yet

Swipe to close, swiping in from the edge, and squeezing neighbouring cards while a panel slides in.

## Notes

Tested in Chromium with stubbed Home Assistant elements. Not yet tried in a real dashboard, in Safari, or on a touch screen.
