---
title: Getting started
description: What you need and how to install DeckHA on a Raspberry Pi.
---


**Current release: v0.3.0 Alpha.** These instructions install the published release tag, not the
development branch. Releases and source code are [on GitHub](https://github.com/adrianoamalfi/deckha).

## What you need

- Ulanzi describes the D200X as having 14 customizable LCD keys and a 5.5-inch screen, along with
  2 buttons and 3 rotary encoders. [See the official product specifications](https://www.ulanzi.de/it/products/d200x-creative-deck?variant=42163985940535).
- The visible control layout has 13 square LCD keys and one wide, pressable key/display: 14 controls
  total. DeckHA handles all 14, along with 2 buttons and 3 rotary encoders.
- Deck firmware 5.3.6
- Raspberry Pi 3 with a current 64-bit Raspberry Pi OS (DeckHA is developed on a Pi 3 Model B,
  Debian 13 based)
- A good power supply for the Pi (official Pi 3 supply: 5.1 V, 2.5 A). With a weak one the Pi
  reports under-voltage once the deck draws power from it
- Home Assistant reachable over the network

DeckHA's images are not stored on the deck: after unplugging it, the deck shows its own profile
again. DeckHA is independent software, not affiliated with or endorsed by Ulanzi or Home Assistant.
Its D200X protocol is reverse engineered. Close Ulanzi Studio while DeckHA is running; it is not
required by DeckHA.

## Install

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone --branch v0.3.0 --depth 1 https://github.com/adrianoamalfi/deckha.git
cd deckha
sudo ./install.sh
```

The installer sets up the package, the udev rule and the service, and starts it. On a first
installation the deck shows the address of the web editor: open it, sign in, paste a Home Assistant
access token and set up the keys. No file needs to be edited.

:::caution[Protect your token]
If the Home Assistant URL starts with `http://`, the token travels unencrypted. Keep DeckHA and Home
Assistant on your trusted local network; do not expose the editor to the internet.
:::

<figure class="wide"><a href="/deckha/editor/sign-in.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/sign-in.webp" alt="The sign-in page of the web editor, asking for the six-digit code shown on the deck" width="2560" height="1720" loading="lazy" /></a><figcaption>The editor asks for a code that only appears on the deck.</figcaption></figure>

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/window-code.png" alt="The wide window showing a six-digit browser code" width="350" height="150" loading="lazy" /><figcaption>The code, on the wide window.</figcaption></figure>
</div>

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

## Upgrade

In the folder you cloned, fetch the new release and run the installer again. It upgrades and
restarts DeckHA; your configuration is left alone. If you no longer have that folder, clone the new
release as under [Install](#install) and run the installer from there.

```bash
cd deckha
git fetch --depth 1 origin tag v0.3.0
git checkout v0.3.0
sudo ./install.sh
```

After upgrading, open [the editor](../web-editor/) to preview weather, set up a reading key or
check the installed version under **Settings → System**. If you have an inline alarm code in
YAML, [move it to the alarm code store](../keys/#alarm-panels).


## Remove DeckHA

Revoke the long-lived token first (in Home Assistant, your profile, Security). Then, on the Pi:

```bash
sudo systemctl disable --now deckha
sudo rm -f /etc/systemd/system/deckha.service /etc/udev/rules.d/99-deckha.rules /usr/local/bin/deckha
sudo rm -f /etc/systemd/journald.conf.d/50-deckha.conf
sudo systemctl daemon-reload
sudo udevadm control --reload-rules
sudo rm -rf /opt/deckha
sudo userdel deckha
```

Your configuration, which holds the token, stays in `/etc/deckha`. Delete it with `sudo rm -rf /etc/deckha`
once you no longer need it. The deck goes back to its own profile as soon as it is unplugged.

## Next

On a first installation the deck shows the address of the [web editor](../web-editor/).
