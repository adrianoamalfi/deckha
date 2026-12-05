---
title: Knobs
description: What turning and pushing the three knobs do.
---


```yaml
dials:
  0: {entity: "light.desk"}
  1: {entity: "media_player.room", step: 2}
```

| Entity | Turning adjusts | Default step |
|---|---|---|
| light (dimmable) | brightness; turning up switches it on, zero switches it off | 5% |
| media player | volume | 5% |
| climate | target temperature, within the entity's limits | the entity's step |
| cover | position | 10% |
| fan (with speeds) | speed, one at a time; zero switches it off | the fan's own speeds |
| number, input number | value, within the entity's limits | the entity's step |
| light with `adjust: color_temp` | colour temperature, within the lamp's limits | 100 K |

```yaml
dials:
  0: {entity: "light.desk", adjust: color_temp}
```

A lamp that is off or showing a colour reports no colour temperature: turning then does nothing,
so the lamp is never switched on by it. A number has nothing to run: pressing a knob or key bound
to one does nothing (the log says so), unless a `service` is written. Numbers are changed without
confirmation, so assign to a knob only those that are safe to move by mistake.

Pressing a knob runs the entity's default action (toggle; play/pause for media players). While a
knob is used the wide window shows its name, value and status, then returns to the clock. Fast
turns are merged: one command is in flight at a time and the last value wins.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-dim-60.png" alt="The wide window showing the desk lamp at 60%" width="300" height="128" loading="lazy" /><figcaption>Brightness.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-volume.png" alt="The wide window showing the speaker volume" width="300" height="128" loading="lazy" /><figcaption>Volume.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-heating.png" alt="The wide window showing the heating set to 21 degrees" width="300" height="128" loading="lazy" /><figcaption>Temperature.</figcaption></figure>
</div>

## Knobs after a touch

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-tuning.png" alt="The wide window with one column for each knob: brightness, colour temperature and colour of the desk lamp" width="300" height="128" loading="lazy" /><figcaption>One column for each knob.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/key-tuning.png" alt="The Desk key with a white frame" width="140" height="140" loading="lazy" /><figcaption>The key that has the knobs.</figcaption></figure>
</div>

A key of a lamp, a fan, a thermostat or a media player can take the knobs for a while, so that
they adjust that one thing:

```yaml
keys:
  0_0:
    tap: {entity: "light.desk"}
    knobs: {0: brightness, 1: color, 2: effect}   # a knob not named keeps doing its usual job
    activate: first                              # what a touch does, see below
knob_seconds: 10                                 # without a touch, then all is as before
```

| Entity | Parameters | One notch |
|---|---|---|
| light | `brightness` | 5%; turning up switches the lamp on |
| light | `color_temp` | 100 K, within the lamp's limits |
| light | `color` | 10° round the colour wheel, keeping the saturation |
| light | `effect` | the next effect of the lamp's list |
| fan | `speed` | one of the fan's own speeds |
| fan | `preset` | the next preset of the fan's list |
| climate | `temperature` | the thermostat's own step; set while off, it does not switch it on |
| climate | `mode` | the next of the thermostat's modes, see below |
| climate | `fan_mode`, `preset` | the next entry of the thermostat's list |
| media player | `volume` | 5% |
| media player | `track` | right: next track; left: previous |
| media player | `source` | the next source of the player's list |

Only what the entity declares can be adjusted; the web editor offers nothing else. A lamp that is
off reports no colour temperature, colour or effect: the window says `OFF` and nothing is sent. A
lamp showing a colour turns white at the first notch of `color_temp` (4000 K), and a white one
turns coloured at the first notch of `color` (the last colour DeckHA saw, otherwise red). Entries
of a list (effect, preset, mode, source) are applied about a second after the knob comes to rest.

**A mode that would switch a thermostat on is never applied by turning.** The window shows `PRESS`
and nothing is sent until you push that knob; on a key with `hold: true` it shows `HOLD` and the
knob has to be held. Turning back to `off`, or giving the knobs back, drops the choice. Choosing
`off` needs no push.

**One turn of the `track` knob skips one track**, however many notches it has: the knob can skip
again after about a second of rest. The window shows the title of the track. A player that is off,
or that cannot skip or has no list of sources at the moment, says so and receives nothing. The web
editor offers every media parameter while a player is at rest, since many declare almost nothing
until they play. Thermostats with two temperatures (low and high) are not covered.

`activate` says what touching the key does:

| `activate` | A touch of the key |
|---|---|
| `first` (default) | off: switches on and takes the knobs; on: the first touch takes them, the second switches off. For a media player, on means playing |
| `every` | does the action and takes the knobs, every time |
| `turning_on` | takes the knobs only when it switches on; switching off gives them back |
| `only` | takes the knobs without acting; pushing one of them does the action |

With `hold: true` a touch only takes the knobs and the action needs the long press, on the key or
on one of its knobs.

While a key has the knobs it is framed in white, and the wide window shows one column for each
knob. Pushing one of its knobs does what the key does. The knobs are the page's again after
`knob_seconds` without a touch (3 to 600), on a press of the wide window, or on another page.
Touching another key with knobs moves them there. Meanwhile pages asked by rules or automations
wait, and so do notices on the window.

Some media players report a change long after accepting it (Spotify: up to half a minute). For
media players a command accepted by Home Assistant counts as success, and the panel keeps the
requested volume until it is reported back, for 40 s at most.
