# Changelog

## 0.3.0 — 2026-12-07

Weather, a calmer service and an easier editor. Still **alpha**.

### Added
- A key can show one entity and, when pressed, act on another (`show:` beside `tap:`): doors, windows, motion, presence, sensors with their unit, booleans and selects. The words and icons follow the device class; the editor has a field "Shows".
- Alarm panels: keys to arm away, home, night, vacation or with bypass, to disarm and to trigger. The key shows the mode (HOME, NIGHT…) and goes red when triggered. Disarming and triggering need a long press. The panel's code is set in the editor and kept on the Pi in a file of its own (`alarm-codes.json`, owner only), never in the keys file, a backup or the diagnostics.
- Settings, System tab: the installed and the latest release (asked of GitHub only when you press the button or open the tab), with one command to copy and run on the Pi to update. Nothing is installed from the editor.
- Settings, System tab: state of the computer (memory, disk, load, temperature, power supply, address, subnet, gateway, DNS), the latest log lines, and a restart of DeckHA when it runs as the system service.

- A weather view for the wide window: condition, temperature and, when the entity gives them,
  humidity and wind. Choose the entity with `window.weather` or in the editor, and preview it
  before saving.
- Pages in the documentation: what each control does, known limits, and how to remove DeckHA.
- A security policy: how to report a vulnerability privately.

### Changed
- The editor has a light and a dark theme (a button in the header; dark by default, light if you choose it). The settings tabs are keyboard navigable (arrows, Home, End). The wide window key has an accessible name that matches what it shows.
- The editor is built on a design system (tokens, light and dark themes, Preact and htm as plain files without a build, a component catalog for development): every part of the page is now a component, with the same behaviour as before.
- Settings are grouped in four tabs: Screen (brightness, rest), Pages (return to first page, automatic pages, knobs), Home Assistant (connection, alarm codes, automations) and System (backup, diagnostics, help).
- With nothing chosen, the editor panel shows the open page (kind, keys set, icon, dot) with a button for its settings, instead of "Nothing chosen".

- Without a D200X on USB the service now waits for it and says so once, instead of restarting
  every five seconds and filling the journal.
- Compact editor controls keep a minimum 44 px touch target, including the inspector header.
- The look cards, badges and other components of the editor keep their own spacing (a page-wide reset was cancelling it), and the bars of the System tab stay on one line.
- The editor holds at 320 px and at large text sizes: the header status lights wrap under the title, the System tab rows and the grids no longer push the page sideways, and the small info buttons have a 44 px touch area.
- The editor takes the look of its controls from one place: the settings tabs fit on one line again, and the System tab, the page rules and the parts of a key are built from catalog components.
- A key that only shows an entity no longer draws a plain reading as switched off, and its preview follows the chosen parts.
- Pressing Enter in the alarm code field saves the code, not the key.
- A new setup offers to guide you through configuring your first key.
- The editor tells a saved configuration from a failed status refresh, and lets you review a
  conflict while keeping your draft.
- Deck and Home Assistant status are shown separately, with recovery actions for common problems.

### Fixed
- Keys report a jammed lock and show opening and closing before a door or valve reaches its final position.
- Alarm actions follow the modes the panel reports. The display distinguishes a transition from a confirmed state.
- The editor reports a saved or removed alarm code directly. A damaged code file is preserved for recovery.
- Downloaded backups and restores remove legacy inline alarm codes. Home Assistant service requests refuse redirects.
- Press feedback and command confirmations take priority over background sensor redraws.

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
