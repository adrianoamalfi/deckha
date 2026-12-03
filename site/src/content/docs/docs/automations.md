---
title: Orders from automations
description: Notices, pages, highlighted keys, wake and rest from Home Assistant.
---


An automation can use the deck to tell something to whoever is near it. It fires the event
`deckha_command`; the deck needs nothing in `keys.yaml` for it.

<figure class="wide"><img class="screen" src="/deckha/deck/board-notice.png" alt="The deck with a notice about the washer on the wide window and violet brackets around the Vacuum key" width="1100" height="672" loading="lazy" /><figcaption>A notice and a highlighted key.</figcaption></figure>

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-notice.png" alt="A notice: Washer, finished, press to close" width="300" height="128" loading="lazy" /><figcaption>A notice.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/window-alert.png" alt="A notice with a red frame: Back door, left open" width="300" height="128" loading="lazy" /><figcaption>With <code>alert: true</code>.</figcaption></figure>
</div>

| `command` | Does | Settings (with what applies if left out) |
|---|---|---|
| `notify` | A notice in the wide window, closed by a press on it or by time | `title` (required), `message`, `id`, `seconds` (30; `0`: until closed), `alert` (`false`; `true`: red frame), `wake` (`true`) |
| `dismiss` | Closes notices | `id` (all of them) |
| `page` | Shows a page | `page` (required), `seconds` (without: as if chosen by hand, so a sub-page still goes back on its own; with: the deck then goes back), `wake` (`false`) |
| `highlight` | Violet brackets on the corners of a key, until it is pressed or time passes | `key` (required), `page` (`home`), `seconds` (60; `0`: until pressed) |
| `clear` | Removes highlights | `key`, `page` (without `key`: all of them, or all of that page) |
| `wake` | Wakes a resting screen | |
| `rest` | Rests the screen until something is touched or `wake` arrives | `level` (`0`; up to `100`) |

A notice about the washing machine, and what happens when somebody presses it:

```yaml
- alias: Washer finished
  triggers:
    - trigger: state
      entity_id: input_boolean.washer_done
      to: "on"
  actions:
    - event: deckha_command
      event_data:
        command: notify
        id: washer
        title: Washer
        message: Finished
        seconds: 0
- alias: Washer notice pressed
  triggers:
    - trigger: event
      event_type: deckha_event
      event_data:
        type: notice_pressed
        id: washer
  actions:
    - action: input_boolean.turn_off
      target:
        entity_id: input_boolean.washer_done
```

```yaml
- event: deckha_command
  event_data: {command: highlight, key: "1_0"}   # in quotes: unquoted, YAML reads a number
- event: deckha_command
  event_data: {command: page, page: media, seconds: 20, wake: true}
```

- Orders only change what the deck shows. None of them acts on the house: what a press on a notice
  does is decided by your automation.
- **The access token must belong to an administrator.** Home Assistant lets only administrators
  listen for such events. With another user the deck works as before, and the log and the editor's
  *Settings* say that automations cannot reach it.
- The newest notice is the one shown; closing it brings back the one before, up to five. A notice
  gives way to the sign-in code and set-up notices, and to a knob being turned.
- A page order waits until the deck has not been touched for 10 s. If you change page yourself
  during a timed visit, you are not taken back.
- An order written wrongly does nothing, and the log says why.
- Orders sent while the deck or the connection is down are lost; highlights and notices do not
  survive a restart.
