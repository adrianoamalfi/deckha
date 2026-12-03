---
title: Screen rest and automatic pages
description: Dim the screen and let pages appear by themselves.
---


Both are set in the editor's *Settings*, or by hand. Without these settings nothing changes.

<figure class="wide"><a href="/deckha/editor/settings.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/settings.webp" alt="The Settings panel with screen rest switched on: dim after 5 minutes, off after 15 more" width="2560" height="1720" loading="lazy" /></a><figcaption>Screen rest in the editor.</figcaption></figure>

```yaml
standby:
  after: 5                    # minutes without a touch before dimming
  dim: 20                     # brightness while dimmed, 0 to 100
  off_after: 15               # further minutes before switching off (optional)
  hours: "23:00-07:00"        # quiet hours, by the clock of the deck host (optional)
  when: {entity: "binary_sensor.night_mode", state: "on"}    # quiet while this holds (optional)
home_after: 10                # minutes without a touch before the first page is back
auto_pages:
  - {entity: "media_player.room", state: "playing", page: "media"}
```

- `standby` needs at least one of `after`, `hours` and `when`. During quiet hours, or while the
  entity is in that state, the screen rests straight away and a touch wakes it for a minute; when
  they end it wakes by itself.
- With the screen at 0, the first key, button or knob only wakes it, and what arrives in the next
  half second is ignored. A dimmed deck acts on the first press.
- The sign-in code and set-up notices keep the screen awake. So does losing Home Assistant, as far
  as the `when` entity is concerned: nothing is held true while it cannot be read.
- An automatic page appears while its entity is in the state, and the deck then goes back to where
  it was. It waits until the deck has not been touched for 10 s. If you change page yourself, you
  are not taken back. With several rules, the first that holds wins. It does not wake the screen.
- A page shown by a rule is not removed until the rule is changed.
