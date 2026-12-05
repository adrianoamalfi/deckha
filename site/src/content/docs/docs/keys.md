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
when pressed. From the next release also fan speed, numbers (always drawn this way) and, with
`adjust: color_temp`, the colour temperature of a lamp:

```yaml
keys:
  2_0: {style: gauge, label: "Desk", tap: {entity: "light.desk"}}
```

Entities without a level, errors and offline states look like on any other key.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/part-gauge.png" alt="A level key reading 70% with a bar" width="140" height="140" loading="lazy" /><figcaption>A light as a level key.</figcaption></figure>
</div>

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
