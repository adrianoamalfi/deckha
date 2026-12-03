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

Pressing a knob runs the entity's default action (toggle; play/pause for media players). While a
knob is used the wide window shows its name, value and status, then returns to the clock. Fast
turns are merged: one command is in flight at a time and the last value wins.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-dim-60.png" alt="The wide window showing the desk lamp at 60%" width="300" height="128" loading="lazy" /><figcaption>Brightness.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-volume.png" alt="The wide window showing the speaker volume" width="300" height="128" loading="lazy" /><figcaption>Volume.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-heating.png" alt="The wide window showing the heating set to 21 degrees" width="300" height="128" loading="lazy" /><figcaption>Temperature.</figcaption></figure>
</div>

Some media players report a change long after accepting it (Spotify: up to half a minute). For
media players a command accepted by Home Assistant counts as success, and the panel keeps the
requested volume until it is reported back, for 40 s at most.
