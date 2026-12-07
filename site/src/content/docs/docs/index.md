---
title: DeckHA documentation
sidebar:
  label: Overview
description: Open-source control deck for Home Assistant, built around the Ulanzi D200X.
---

**DeckHA — Open-source control deck for Home Assistant.**

DeckHA is independent open-source software that connects the Ulanzi D200X to Home Assistant. A
Raspberry Pi runs it, so no desktop computer has to stay on. The project is
[on GitHub](https://github.com/adrianoamalfi/deckha).

<figure class="wide product-reference"><a href="https://www.ulanzi.de/it/products/d200x-creative-deck?variant=42163985940535"><img src="https://www.ulanzi.de/cdn/shop/files/1_bf2aaaae-d9fb-487b-8f65-4b1ee097e7ae.webp?v=1774322039&amp;width=1946" alt="Ulanzi D200X control deck, viewed at an angle with its LCD keys, separate wide display, three rotary knobs and two buttons" width="1946" height="1200" loading="eager" referrerpolicy="no-referrer" /></a><figcaption>Product photo from Ulanzi’s official product page. DeckHA is independent software, not affiliated with or endorsed by Ulanzi or Home Assistant.</figcaption></figure>

Ulanzi describes the D200X as having **14 customizable LCD keys** and a **5.5-inch screen**, along
with three knobs and two buttons. Its visible control layout has 13 square LCD keys and one wide,
pressable key/display: 14 controls total. DeckHA **handles all 14 controls**, all three knobs
and both buttons. See
[getting started](./getting-started/) for the supported setup and
[Ulanzi’s product details](https://www.ulanzi.de/it/products/d200x-creative-deck?variant=42163985940535).

<figure class="wide"><img class="screen" src="/deckha/deck/board-home.png" alt="DeckHA's illustrated first page: lamps, coffee and fan on, heating and speaker with level bars, and the wide display with temperature, humidity and weather" width="1100" height="672" loading="lazy" /><figcaption>Interface illustration drawn by DeckHA with invented data; it is not a photograph of the D200X.</figcaption></figure>

:::caution[Alpha]
The latest release is **v0.3.0 Alpha**. DeckHA is young, and things can still break or change.
[What is new](./status/) · [Report a problem on GitHub](https://github.com/adrianoamalfi/deckha/issues/new/choose)
:::

## Start here

1. [Getting started](./getting-started/): what you need and the installation.
2. [Web editor](./web-editor/): set up keys, knobs and the window from a browser.
3. [Orders from automations](./automations/): let Home Assistant talk to you through the deck.

Something not working? See [troubleshooting](./troubleshooting/) or [open an issue](https://github.com/adrianoamalfi/deckha/issues/new/choose).
