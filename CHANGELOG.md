# Changelog

## 0.2.0 — 2026-12-05

Control and comfort. Still **alpha**.

### Added

- A key of a lamp or a fan can take the knobs when touched, to adjust brightness, colour
  temperature, colour, effect, fan speed or preset, one column for each on the wide window; what
  the touch does is chosen per key, and all of it can be set in the web editor.
- Thermostats and media players can take the knobs too: temperature, mode, fan and preset; volume,
  track and source. A mode that would switch a thermostat on waits for a push of its knob, and one
  turn of the track knob skips one track.
- Pages can have their own icon, shown on the keys that open them, and those keys show an amber dot
  while something is on in the page: automatic, for chosen entities, or off. The dot appears by
  itself on existing setups.
- Backup and restore of the configuration from the web editor, without the Home Assistant address
  and token, and a downloadable diagnostics file with names replaced.
- Knobs and level keys for fan speed, `number` and `input_number` entities, and, with
  `adjust: color_temp`, the colour temperature of lamps; all of them can be set in the web editor.
- The log says when a gesture arrived and did nothing, and why; the hourly health line counts what
  came from the deck.
- The web editor says when a label does not fit on a key.
- Links to report a problem or suggest something on GitHub, in the web editor, the website and the
  documentation, with issue forms.

### Fixed

- A command refused by Home Assistant now leaves its reason in the log; a media player with nothing
  to play says so on the wide window.
- The web editor no longer offers a playing media player the commands it says it cannot do.

## 0.1.0 — 2026-12-03

First public release, **alpha**.

### Added

- Service for a Raspberry Pi that connects an Ulanzi D200X to Home Assistant over USB: all 14
  controls (13 square LCD keys and one wide pressable key/display), two buttons and three knobs.
- Keys show the state Home Assistant reports, including waiting, failed, unavailable and offline.
- Knobs for brightness, volume, climate temperature and cover position; instrument keys.
- Pages and sub-pages; the wide window shows the clock, chosen values or what is playing.
- Long press for actions that need care; unlocking, alarms and openings are refused without it.
- Web editor on the local network, with sign-in by a code shown on the deck.
- Screen rest, pages that appear by themselves, and orders from Home Assistant automations:
  notices, pages, highlighted keys, wake and rest.
- Installer, hardened systemd service with watchdog, optional logs kept across restarts.
