---
title: DeckHA documentation
sidebar:
  label: Overview
description: Turn an Ulanzi D200X into a Home Assistant controller with a Raspberry Pi.
---

DeckHA turns an Ulanzi D200X into a Home Assistant controller: thirteen keys with their own
screens, a wide window, two buttons and three knobs. A Raspberry Pi runs it, so no computer has to
stay on, and each key shows the state Home Assistant reports.

<figure class="wide"><img class="screen" src="/deckha/deck/board-home.png" alt="The deck's first page: lamps, coffee and fan on, heating and speaker with level bars, and the wide window with temperature, humidity and weather" width="1100" height="672" loading="lazy" /><figcaption>A first page as DeckHA draws it. All pictures in these pages are made by the software itself from invented data.</figcaption></figure>

:::caution[Alpha]
DeckHA works with a real D200X, a Raspberry Pi 3 and Home Assistant. It has not yet run for
several days in a row or been installed on a freshly written SD card. See
[what has been tested](./status/).
:::

## Start here

1. [Getting started](./getting-started/): what you need and the installation.
2. [Web editor](./web-editor/): set up keys, knobs and the window from a browser.
3. [Orders from automations](./automations/): let Home Assistant talk to you through the deck.

Something not working? See [troubleshooting](./troubleshooting/).
