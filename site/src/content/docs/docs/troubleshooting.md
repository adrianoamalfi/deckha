---
title: Troubleshooting
description: Where to look when the deck, the editor or Home Assistant do not answer.
---

## Read the log

```bash
journalctl -u deckha -f
```

A health line is written every hour. Mistakes in `keys.yaml` are reported at start with the file
and the place.

## What a key is telling you

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/state-offline.png" alt="A key reading OFFLINE" width="140" height="140" loading="lazy" /><figcaption>Home Assistant is out of reach.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/state-missing.png" alt="A key reading NOT FOUND" width="140" height="140" loading="lazy" /><figcaption>No entity has that id.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/state-error.png" alt="A key reading ERROR" width="140" height="140" loading="lazy" /><figcaption>The command did not go through.</figcaption></figure>
</div>

The [full list of states](../keys/#what-a-key-shows) is on the keys page.

## The deck does not light up

- Close Ulanzi Studio if the deck is plugged into a computer that runs it.
- Check that the deck is seen over USB with `deckha --detect`, and try the
  [hardware check](../development/#hardware-check).
- After unplugging, the deck shows its own profile again until DeckHA finds it; the service
  restarts on its own until the deck is back.

## The Raspberry Pi reports under-voltage

Use a good power supply (official Pi 3 supply: 5.1 V, 2.5 A). A weak one is not enough once the
deck draws power from the Pi.

## A key says the token was rejected

DeckHA does not retry a rejected token, since repeated failures can get the host banned. Open the
editor's address shown on the deck and paste a new long-lived access token.

## Automations do not reach the deck

The access token must belong to a Home Assistant administrator. The log and the editor's
*Settings* say when it does not. Orders written wrongly do nothing, and the log says why. See
[orders from automations](../automations/).

## The editor does not open

Open `http://<deck host>:8080` from the same network. The six-digit code appears on the wide window
and lasts 2 minutes; after five wrong tries you have to wait.

## After a longer run

```bash
sudo bash systemd/soak-report.sh
```

Run from the source folder, it sums up restarts, errors, lost connections and under-voltage of the
last 48 hours.

## Still stuck?

[Open an issue on GitHub](https://github.com/adrianoamalfi/deckha/issues/new/choose), or look through the [open ones](https://github.com/adrianoamalfi/deckha/issues). Say
what you did, what you expected and what happened, and attach the [diagnostics
file](../web-editor/#backup-and-diagnostics): *Settings* → *Download diagnostics* in the web editor.
Read it before you share it, and never post your Home Assistant token.
