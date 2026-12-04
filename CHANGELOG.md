# Changelog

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

### Remaining release checks

- Installation on a freshly written SD card, following the published steps only.
- Use over several days (the longest watched run lasted two hours, with no errors or restarts).
- Raspberry Pi models other than the 3.

The [status page](https://adrianoamalfi.github.io/deckha/docs/status/) lists the remaining release
checks.
