# Changelog

## 0.1.0 — 2026-12-03

First public release, **alpha**.

### Added

- Service for a Raspberry Pi that connects an Ulanzi D200X to Home Assistant over USB: thirteen
  keys, the wide window, two buttons and three knobs.
- Keys show the state Home Assistant reports, including waiting, failed, unavailable and offline.
- Knobs for brightness, volume, climate temperature and cover position; instrument keys.
- Pages and sub-pages; the wide window shows the clock, chosen values or what is playing.
- Long press for actions that need care; unlocking, alarms and openings are refused without it.
- Web editor on the local network, with sign-in by a code shown on the deck.
- Screen rest, pages that appear by themselves, and orders from Home Assistant automations:
  notices, pages, highlighted keys, wake and rest.
- Installer, hardened systemd service with watchdog, optional logs kept across restarts.

### Not verified yet

- Installation on a freshly written SD card, following the published steps only.
- Use over several days (the longest watched run lasted two hours, with no errors or restarts).
- On the physical deck: quiet hours, values as bars or one large value, `STARTING`, the automatic
  return from a sub-page, and orders with a token that has no administrator rights.
- In the web editor against the physical deck: knobs, brightness, the Home Assistant connection,
  the first run and the reorganised features.
- Recovery after a network outage on the Raspberry Pi; cover knobs on a real cover; key actions
  on real entities other than lights (one long press on a climate key was tried).
- Raspberry Pi models other than the 3.

The [status page](https://adrianoamalfi.github.io/deckha/docs/status/) lists each capability and
how it was checked.
