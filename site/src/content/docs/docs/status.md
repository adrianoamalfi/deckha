---
title: Status
description: What works, and how it was checked.
---


| Capability | State | Verified with |
|---|---|---|
| Detect the D200X over USB (`deckha --detect`) | works | real device, on macOS |
| Key images, brightness, clock in the wide window | works | real device, on macOS |
| Input from 13 keys, wide window, 2 buttons, 3 knobs | works | real device, on macOS |
| Key press → service call → confirmed state on the key | works | real device and Home Assistant (two lights) |
| Offline, reconnection, rejected token, failed or unconfirmed commands | works | simulated Home Assistant in tests |
| Key actions on domains other than lights | untried on real entities | tests |
| Knobs: brightness, volume, climate temperature | works | real device and Home Assistant, on macOS |
| Knobs: cover position | untried on a real cover | tests |
| Instrument keys (`style: gauge`) | works | real device and Home Assistant, on macOS |
| Long press (`hold: true`) | works on a key; knobs and refused actions untried on the device | real device and Home Assistant (a climate key); tests |
| YAML configuration, mistakes reported at start | works | tests |
| Web editor: sign-in with a code, keys changed from the browser | works | real device (sign-in and saving), tests |
| Web editor: buttons | works | real device (saved from the browser), tests |
| Web editor: knobs, brightness, Home Assistant connection, first run | works in tests, untried on the device | simulated deck and Home Assistant |
| Web editor reorganised: press, look, move and copy with undo, page menu, window previews; held keys marked on the deck | works in tests and in a browser, untried on the device | simulated deck and Home Assistant |
| Pages and sub-pages, on the deck and in the web editor | works; automatic return from a sub-page not separately confirmed on the device | real device and Home Assistant; tests |
| Wide window: now playing with cover, chosen values, page name, pressing to change view | works; return after music not separately checked on the device | real device and Home Assistant; tests |
| Recovery: restart when frozen or after a reboot, logs kept across restarts, return after losing Home Assistant | works; a two hour run showed no errors or restarts | real Raspberry Pi 3 and Home Assistant; tests |
| Hiding and ordering the parts of a key; values as arcs, bars or one large value | hiding, ordering and arcs seen on the device; bars and the large value not confirmed there | real device; tests |
| Web editor: move, swap, copy and paste controls; duplicate and reorder pages | works in tests and a desktop browser | simulated deck and Home Assistant |
| Screen rest (dim, then off), automatic pages, return to the first page | works; quiet hours untried on the device | real device and Home Assistant (inactivity and an entity condition); tests |
| Orders from automations: notices, pages, highlighted keys, wake and rest; the answer to a pressed notice | works; a token without administrator rights only in tests | real device, Raspberry Pi 3 and Home Assistant; tests |
| Long names on two lines, `STARTING` while Home Assistant starts | long names seen on the device; `STARTING` untried there | real device; simulated Home Assistant in tests |
| Installation and service at boot | works | Raspberry Pi 3, 64-bit OS |
| Installation on a freshly written SD card, following these steps only | untried | — |
| Recovery after unplugging the deck, a reboot, a Home Assistant restart | works | Raspberry Pi 3 and real device |
| Recovery after a network outage | untried on the Pi | simulated Home Assistant in tests |
| Long-term stability | **unverified** | — |
