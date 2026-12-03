---
title: Getting started
description: What you need and how to install DeckHA on a Raspberry Pi.
---


## What you need

- Ulanzi D200X: 13 square LCD keys, a wide window, 2 buttons, 3 pressable knobs
  (tested with firmware 5.3.6)
- Raspberry Pi 3 with a current 64-bit Raspberry Pi OS (tested: Pi 3 Model B, Debian 13 based);
  other models are untried
- A good power supply for the Pi (official Pi 3 supply: 5.1 V, 2.5 A). With a weak one the Pi
  reports under-voltage once the deck draws power from it
- Home Assistant reachable over the network

DeckHA's images are not stored on the deck: after unplugging it, the deck shows its own profile
again. Close Ulanzi Studio while DeckHA is running. The protocol is reverse engineered and not
endorsed by Ulanzi.

## Install

These steps have not yet been tried on a freshly written SD card.

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone https://github.com/adrianoamalfi/deckha.git
cd deckha
sudo ./install.sh
```

The installer sets up the package, the udev rule and the service, and starts it. On a first
installation the deck shows the address of the web editor: open it, sign in, paste a Home Assistant
access token and set up the keys. No file needs to be edited.

<figure class="wide"><a href="/deckha/editor/sign-in.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/sign-in.webp" alt="The sign-in page of the web editor, asking for the six-digit code shown on the deck" width="2560" height="1720" loading="lazy" /></a><figcaption>The editor asks for a code that only appears on the deck.</figcaption></figure>

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-code.png" alt="The wide window showing a six-digit browser code" width="350" height="150" loading="lazy" /><figcaption>The code, on the wide window.</figcaption></figure>
</div>

Running the installer again upgrades and restarts DeckHA; your configuration is left alone.

The service restarts on its own when the deck is unplugged, until it is back, and also if DeckHA
stops responding (systemd watchdog, 30 s). It runs confined: it can use the network and the deck,
and write only in `/etc/deckha`. Logs, with a health line every hour:

```bash
journalctl -u deckha -f
```

Raspberry Pi OS keeps logs in memory, so a restart erases them. To keep them on the SD card, 50 MB
at most (this setting applies to the logs of the whole system):

```bash
sudo ./install.sh --keep-logs
```

To sum up how the last 48 hours went (restarts, errors, lost connections, undervoltage):

```bash
sudo bash systemd/soak-report.sh
```

The configuration is in `/etc/deckha/keys.yaml`, open to root and the service only. Change it from
the [web editor](../web-editor/), or edit the file with `sudo` and run `sudo systemctl restart deckha`.

## Next

On a first installation the deck shows the address of the [web editor](../web-editor/).
