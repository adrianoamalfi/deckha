---
title: Wide window
description: Clock, now playing, chosen values and page names.
---


Without a word about it in the file, the wide window shows the deck's clock. It can also show the
track a media player is playing, up to three values, the weather and the name of a page just
opened:

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-playing.png" alt="The wide window with cover, title, artist and progress of a track" width="300" height="128" loading="lazy" /><figcaption>Now playing.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-values.png" alt="Three readings as numbers" width="300" height="128" loading="lazy" /><figcaption>Chosen values.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-weather.png" alt="Current weather with temperature, condition, humidity and wind" width="300" height="128" loading="lazy" /><figcaption>Current weather.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-page.png" alt="The wide window showing the page name Lamps" width="300" height="128" loading="lazy" /><figcaption>A page just opened.</figcaption></figure>
</div>

```yaml
window:
  views: [clock, playing, values, weather]   # the order pressing the window goes round
  player: "media_player.living_room"    # whose track "playing" shows
  weather: "weather.home"               # whose weather "weather" shows
values:                                 # the first page's values, up to three
  - {entity: "sensor.living_room_temperature", label: "Indoor"}
  - {entity: "weather.home", label: "Outside"}
pages:
  media:
    window: playing                     # the view shown on arriving on this page
  garden:
    values:                             # this page's own values
      - {entity: "sensor.garden_humidity", icon: "mdi:water-percent"}
```

- Pressing the window moves to the next view; a view with nothing to show is skipped.
- When the player starts, the window turns to the track by itself, and goes back when it stops.
  Paused tracks stay, marked `PAUSED`. Pressing during music moves on, and it does not take the
  window again until it next starts.
- The weather view shows the condition and the temperature of a weather entity, with its
  humidity and wind when it reports them. It reads the current weather, not the forecast. It is
  skipped while there is no weather entity or Home Assistant has no reading for it.
- A page without `values` shows those of the first page; `values: []` shows none.
- Every page change shows the page's name for a moment. A knob in use, the sign-in code and
  notices come first. So does a key that has
  [the knobs](../knobs/#knobs-after-a-touch): notices from Home Assistant wait until it lets them
  go.
- The cover is asked only of Home Assistant itself. A player that gives an address elsewhere gets
  a music icon instead.
- `views` is optional (all four, in the order above); `window:`, `values:` or a page's `window:`
  is enough to turn the feature on.

## How the values look

```yaml
values_style: arcs                      # numbers (default), arcs, bars or big
values:
  - {entity: "sensor.living_room_temperature", label: "Indoor"}
  - {entity: "sensor.power", label: "Power", min: 0, max: 3000}
pages:
  garden:
    values_style: bars                  # without it, the style of the first page
```

`big` shows only the first value. Percentages go from 0 to 100 and temperatures from 0 to 40 °C
(32 to 104 °F); anything else needs `min` and `max`, otherwise no level is drawn.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-values.png" alt="Three readings as numbers" width="300" height="128" loading="lazy" /><figcaption><code>numbers</code></figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-values-arcs.png" alt="Three readings as arcs" width="300" height="128" loading="lazy" /><figcaption><code>arcs</code></figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-values-bars.png" alt="Three readings as bars" width="300" height="128" loading="lazy" /><figcaption><code>bars</code></figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-values-big.png" alt="One large reading with an arc" width="300" height="128" loading="lazy" /><figcaption><code>big</code></figcaption></figure>
</div>
