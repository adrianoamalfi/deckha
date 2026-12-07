---
title: Known limits
description: What DeckHA does not do, and what to keep in mind.
---

- **One deck.** DeckHA drives one Ulanzi D200X at a time, over USB, with firmware 5.3.6.
- **Reverse-engineered protocol.** DeckHA is independent software. Ulanzi can change the firmware.
  Close Ulanzi Studio while DeckHA runs.
- **Nothing is stored on the deck.** After you unplug it, the deck shows its own profile again.
- **Home Assistant only.** DeckHA talks to one Home Assistant, with a long-lived access token. A
  rejected token is not tried again by itself: replace it in the web editor.
- **Orders from Home Assistant need an administrator.** Notices, page changes and marks sent by
  automations arrive only when the token belongs to an administrator user.
- **Guarded controls.** Unlocking, disarming or triggering an alarm, opening valves and opening
  garage, gate or door covers require a [long press](../keys/#long-press). A scene, script or
  automation can still open things: protect them yourself.
- **Numbers change without confirmation.** Give a knob only numbers that are safe to move by mistake.
- **Lamps that are off or showing a colour** report no colour temperature, so a knob set to it does
  nothing and never switches the lamp on.
- **The web editor listens on your network.** It asks for a code shown on the deck. Keep it off the
  internet.
- **Alpha.** Things can still change between versions: read the [changelog](https://github.com/adrianoamalfi/deckha/blob/main/CHANGELOG.md) before you upgrade.
