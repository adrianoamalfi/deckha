---
title: Releases and help
description: The current release of DeckHA, what is new in it and where to report a problem.
---

**Latest release: [v0.2.0 Alpha](https://github.com/adrianoamalfi/deckha/releases/tag/v0.2.0).** Alpha means that DeckHA is young:
things can still break or change between versions.

## New in 0.2.0

- Touch a key of a lamp, fan, thermostat or player and the [knobs take its
  settings](../knobs/#knobs-after-a-touch).
- Knobs and level keys for fan speed, Home Assistant numbers and the colour temperature of lamps.
- Pages with their own [icon and a dot](../pages/#icon-and-dot) while something is on in them.
- [Backup, restore and diagnostics](../web-editor/#backup-and-diagnostics) in the web editor.
- Clearer messages when a command is refused or a press does nothing.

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
