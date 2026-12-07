---
title: Keys
description: What a key shows, its parts, levels and long press.
---


## What a key shows

| Picture | Key | Meaning |
|---|---|---|
| <img class="screen" src="/deckha/deck/state-guarded.png" alt="A key with a blue corner" width="196" height="196" loading="lazy" /> | coloured corner at the top right | the key acts only when held |
| <img class="screen" src="/deckha/deck/state-on.png" alt="A filled amber key reading 70%" width="196" height="196" loading="lazy" /> | filled amber, `ON` / `OPEN` / `UNLOCKED` or a brightness | state confirmed by Home Assistant |
| <img class="screen" src="/deckha/deck/state-off.png" alt="A dark key reading OFF" width="196" height="196" loading="lazy" /> | dark, grey, `OFF` / `CLOSED` / `LOCKED` | state confirmed by Home Assistant |
| <img class="screen" src="/deckha/deck/state-action.png" alt="A key with a white icon and no state word" width="196" height="196" loading="lazy" /> | white icon, no word | action without a state (scene, script) |
| <img class="screen" src="/deckha/deck/state-wait.png" alt="A key with a blue frame reading WAIT" width="196" height="196" loading="lazy" /> | blue frame, `WAIT` | command sent, waiting for confirmation |
| <img class="screen" src="/deckha/deck/state-hold.png" alt="A key with a half closed frame reading HOLD" width="196" height="196" loading="lazy" /> | frame closing around the key, `HOLD` | keep the key pressed: the action runs when the frame is closed |
| <img class="screen" src="/deckha/deck/state-error.png" alt="A key with a red frame reading ERROR" width="196" height="196" loading="lazy" /> | red frame, `ERROR` | the command failed, was refused or was not confirmed within 5 s |
| <img class="screen" src="/deckha/deck/state-unavailable.png" alt="A grey key reading N/A" width="196" height="196" loading="lazy" /> | `N/A` | Home Assistant reports the entity as unavailable |
| <img class="screen" src="/deckha/deck/state-missing.png" alt="A key with a red frame reading NOT FOUND" width="196" height="196" loading="lazy" /> | red frame, `NOT FOUND` | no entity with that id |
| — | `STARTING` | Home Assistant is still starting and the entity is not there yet |
| <img class="screen" src="/deckha/deck/state-offline.png" alt="A grey key reading OFFLINE" width="196" height="196" loading="lazy" /> | `OFFLINE` | Home Assistant is unreachable, or DeckHA has stopped |

A name too long for one line takes two, with a smaller icon.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/part-long-name.png" alt="A lit key with a name on two lines" width="140" height="140" loading="lazy" /><figcaption>A long name.</figcaption></figure>
</div>

Name and icon come from Home Assistant. `label` and `icon` in the config override them; `icon`
accepts a Material Design Icons name (`mdi:sofa`) or an image file relative to the config file.

## Parts of a key

A key has a state word (or value), an icon and a label. Any of them can be hidden, and they can be
put in another order:

```yaml
keys:
  0_0:
    tap: {entity: "light.desk"}
    hide: [state]                       # at least one part stays
    order: [label, icon, state]         # from the top; default: state, icon, label
```

Hiding the state removes `ON`, `OFF` and percentages. Warnings such as `OFFLINE`, `ERROR`,
`NOT FOUND` or `WAIT` are always shown. In the web editor this is "Parts shown and their order".

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/state-on.png" alt="A lit key with state, icon and label" width="140" height="140" loading="lazy" /><figcaption>As it comes.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/part-order.png" alt="A lit key with the label on top and the state at the bottom" width="140" height="140" loading="lazy" /><figcaption><code>order: [label, icon, state]</code></figcaption></figure>
<figure><img class="screen" src="/deckha/deck/part-hidden.png" alt="A lit key with only icon and label" width="140" height="140" loading="lazy" /><figcaption><code>hide: [state]</code></figcaption></figure>
</div>

## Level keys

A key with `style: gauge` shows the level of its entity (brightness, volume, target temperature,
cover position) with a bar, follows the knob bound to the same entity and runs the default action
when pressed. The display also supports fan speed, Home Assistant numbers and, with
`adjust: color_temp`, a lamp’s colour temperature.

```yaml
keys:
  2_0: {style: gauge, label: "Desk", tap: {entity: "light.desk"}}
```

Entities without a level, errors and offline states look like on any other key.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/part-gauge.png" alt="A level key reading 70% with a bar" width="140" height="140" loading="lazy" /><figcaption>A light as a level key.</figcaption></figure>
</div>

## Show one entity, press another

```yaml
keys:
  0_0: {show: "binary_sensor.front_door", tap: {entity: "light.hall", service: turn_on}, label: "Door"}
  0_1: {show: "sensor.living_room_temperature"}
```

`show` is the entity the key draws; `tap` is what pressing does, on the same entity or on another.
Without `show` the key draws the entity it acts on, as before. Without `tap` the key only shows
and pressing it does nothing. A key that shows a page (`page:`) cannot also show an entity.

What a key says depends on the kind of entity. A door, window or garage sensor says OPEN or CLOSED;
a motion sensor MOTION or CLEAR; other detectors say what they detect (WET, SMOKE, LOW for a battery…).
A person says HOME or AWAY. A sensor, number or input number says its value with the unit (21.5°C,
230 W). A select says its option. The key is lit when something wants attention (open, moving, wet) and
dark otherwise; a plain reading is not lit. The icon follows what is detected or measured, unless the
key has its own.

## Alarm panels

```yaml
keys:
  0_0: {tap: {entity: "alarm_control_panel.house", service: alarm_arm_home}, label: "Home"}
  0_1: {tap: {entity: "alarm_control_panel.house", service: alarm_arm_night}, label: "Night"}
  0_2: {tap: {entity: "alarm_control_panel.house", service: alarm_disarm}, hold: true, label: "Disarm"}
```

An alarm panel key can arm away (the default), home, night, vacation or with bypass, disarm, or
trigger. The key shows the mode the panel is in: HOME, AWAY, NIGHT, VACATION, BYPASS, ARMING,
DISARMING or DISARMED, and goes red with ALARM when it is triggered. Disarming and triggering need a
[long press](#long-press); the editor chooses it for you.

Set the panel's code in the key's form or under **Settings → Home Assistant → Alarm codes**. The
same code applies to keys, buttons and knobs that act on that panel. DeckHA stores it in
`alarm-codes.json` beside `keys.yaml`, with owner-only permissions. Downloaded backups and
diagnostics omit codes. After restoring to a new host, enter each code again.

If you previously wrote a code inside an action in YAML, save it in the editor and remove the
inline field. A code set in the editor takes precedence. Remove older copies of the configuration
that still contain the inline value.

## Long press

```yaml
keys:
  2_2: {style: gauge, label: "Heating", tap: {entity: "climate.living_room"}, hold: true}
dials:
  2: {entity: "climate.living_room", hold: true}
```

With `hold: true` a key, button or knob press acts only after being held for one second. It is a
guard on the same action, not a second one. Such a key has a coloured corner at the top right. A frame
closes around the key (the wide window shows a bar for a knob) while you hold; letting go earlier
does nothing and leaves the empty frame up for a moment. Turning a knob is not affected, and turning
it while it is pressed cancels the press. A physical button has no display, so it gives no
indication.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/state-guarded.png" alt="A key with a blue corner reading CLOSED" width="140" height="140" loading="lazy" /><figcaption>Guarded: the corner.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/state-hold.png" alt="The same key while held, the frame closing around it" width="140" height="140" loading="lazy" /><figcaption>While it is held.</figcaption></figure>
</div>
