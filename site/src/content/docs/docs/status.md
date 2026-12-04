---
title: Status
description: Current release, hardware use and remaining release checks.
---

**Latest release: v0.1.0 Alpha.** It has been used with a real D200X, Raspberry Pi 3 and Home
Assistant.

## Included in v0.1.0

- All 14 D200X controls: 13 square LCD keys and the wide pressable key/display, plus three knobs and
  two buttons.
- Home Assistant state on keys, including waiting, failure, unavailable and offline states.
- Actions and turning controls for lights, volume, climate and covers; instrument keys.
- Pages and sub-pages; clock, selected values and now playing on the wide display.
- Long press for actions that need care; unlocking, alarms and openings are refused without it.
- Browser editor, screen rest, automatic pages and orders from Home Assistant automations.
- Installer and systemd service with watchdog and restart recovery.

## Remaining release checks

- Install using only the published instructions on a freshly written SD card.
- Run continuously for several days. The longest observed run was two hours without errors or
  restarts.
- Raspberry Pi models beyond the Pi 3.

Ulanzi describes the D200X as having 14 customizable LCD keys and a 5.5-inch screen. The visible
control layout has 13 square keys plus one wide, pressable key/display. DeckHA v0.1.0 handles all 14
controls, three knobs and two buttons. See [getting started](../getting-started/) and
[the v0.1.0 release](https://github.com/adrianoamalfi/deckha/releases/tag/v0.1.0).
