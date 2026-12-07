---
title: Releases and help
description: The current release of DeckHA, what is new in it and where to report a problem.
---

**Latest release: [v0.3.0 Alpha](https://github.com/adrianoamalfi/deckha/releases/tag/v0.3.0).** Alpha means that DeckHA is young:
things can still break or change between versions.

## New in 0.3.0

- A [key can show a live entity](../keys/#show-one-entity-press-another) and optionally act on
  another entity when pressed.
- [Alarm panel controls](../keys/#alarm-panels) for supported modes, with long presses for disarming
  and triggering and a separate store for each panel’s code.
- [Current weather](../wide-window/) on the wide window, with a preview in the editor.
- [Web editor](../web-editor/) with light and dark themes, page settings and separate status for
  the deck and Home Assistant. The System tab includes host status, logs, version, updates and backups.
- The service waits when the D200X is unplugged. Readings yield to press feedback and command
  confirmations when the display is busy.

The full list is in the [changelog](https://github.com/adrianoamalfi/deckha/blob/main/CHANGELOG.md). To upgrade, see [getting
started](../getting-started/#upgrade).

## What DeckHA handles

All 14 controls of the Ulanzi D200X (13 square LCD keys and the wide pressable key/display), the
three knobs and the two buttons.

## Report a problem or suggest something

DeckHA is open source and lives [on GitHub](https://github.com/adrianoamalfi/deckha). [Open an issue](https://github.com/adrianoamalfi/deckha/issues/new/choose): say what
you did, what you expected and what happened, and attach the [diagnostics
file](../web-editor/#backup-and-diagnostics). Read it before you share it, and never post your Home
Assistant token.
