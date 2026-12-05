---
title: Web editor
description: Set up the deck from a browser.
---


With DeckHA running, open `http://<deck host>:8080` from a computer or a phone on your network.
Press *Show the code on the deck* and type the six digits that appear on the wide window.

<figure class="wide"><a href="/deckha/editor/key.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/key.webp" alt="The web editor with the deck on the left and the settings of the Desk key on the right" width="2560" height="1720" loading="lazy" /></a><figcaption>A key being set up: what it does, how to press it and how it looks.</figcaption></figure>

The editor shows the deck: choose a key, a button, a knob or the wide window to change it. The
drawing says what each control does: a coloured corner (keys) or `HOLD` (buttons and knobs) marks
what has to be held, knobs say what turning and pushing do, and on further pages dashed controls
are the ones set on the first page.

- **Keys:** *What it does* (an entity and an action, such as *Next track*, or another page), *How
  to press* (*Tap* or *Hold 1 s*) and *Look* (*Icon* or *Level*, chosen from real pictures). *Level*
  is greyed out, with the reason, where there will never be one. Label, icon and the parts shown are
  folded below. The preview and *Save to deck* stay in sight.
  In the next release a key of a lamp, fan, thermostat or media player also has *Knobs after a
  touch*: what each knob
  adjusts once the key is touched, and what that touch does (see
  [knobs](../knobs/#knobs-after-a-touch)).
- **Buttons:** an entity and action with *Tap* or *Hold 1 s*, or another page (the label only helps
  you in the editor).
- **Pages:** the tabs above the deck switch between them, *+ Page* adds one, and *⋯* beside the open
  tab renames, removes, moves or duplicates it. Sub-pages say which page opens them. A page opened
  by a key is removed only after that key is changed. In the next release that menu entry is
  *Page settings…*, which also sets the page's [icon and dot](../pages/#icon-and-dot).
- **Knobs:** what turning adjusts and by how much, what pushing does (the same entity, another
  one or nothing), label, icon and *Push* or *Hold 1 s*.
- **Wide window:** a preview of each view, also before saving; for *this page* the view shown on
  arriving, up to three values (those of the first page unless the page has its own) and how they
  are drawn; for *all pages* the views pressing goes round and the media player.
- **Settings:** brightness; screen rest, the return to the first page and automatic pages; and the
  Home Assistant address and token. A new connection is tried before it is saved and is used
  without restarting. Changing the address asks for the token again. In the next release also how
  long a key keeps the knobs.

<figure class="wide"><a href="/deckha/editor/knob.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/knob.webp" alt="The settings of a knob: what turning adjusts, what pushing does, label and icon" width="2560" height="1720" loading="lazy" /></a><figcaption>A knob.</figcaption></figure>

<figure class="wide"><a href="/deckha/editor/window.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/window.webp" alt="The settings of the wide window, with a preview of the values view" width="2560" height="1720" loading="lazy" /></a><figcaption>The wide window.</figcaption></figure>

<figure class="wide"><a href="/deckha/editor/settings.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/settings.webp" alt="The Settings panel with brightness and screen rest" width="2560" height="1720" loading="lazy" /></a><figcaption>Settings: brightness and screen rest.</figcaption></figure>

If Home Assistant rejects the token, DeckHA keeps running, does not try it again (repeated failures
can get the host banned) and shows the editor's address on the deck: paste a new token there.

- Saving changes only what you edited in `keys.yaml`: comments and the rest stay as you wrote them,
  and the previous version is kept as `keys.yaml.bak` (it holds the token too). Saving a new
  connection removes that copy, so that a replaced token does not stay behind.
- A code lasts 2 minutes; after five wrong tries you must wait, longer each time. A browser stays
  signed in until DeckHA restarts, 30 days at most.
- The token is never sent to the browser. The editor speaks plain HTTP: use it only on a network
  you trust, and do not expose the port to the internet.
- Anyone on your network can make a code appear on the deck, but needs to see it to get in.
- `--web-port` changes the port, `--web-port 0` turns the editor off. `--web-host 127.0.0.1`
  keeps it on the host itself.

## Backup and diagnostics

Both are in *Settings*, with a link to report a problem on GitHub.

- *Download backup* saves `keys.yaml` as you wrote it, comments included, without the
  `home_assistant` settings; anything that looks like a token is blanked out. Pictures you use as
  icons are separate files and are not in it.
- *Restore from a file…* says what the file holds and asks before replacing your setup. The file is
  checked as at start-up; the connection to Home Assistant stays as it is, and *Undo* takes the
  restore back.
- *Download diagnostics* saves a text file for a problem report: versions, Raspberry Pi model,
  power supply and temperature, deck and Home Assistant status, your setup and the log since
  DeckHA started (the latest 500 lines). The token and address are left out; entity ids, names,
  pages and free text are replaced where DeckHA can tell them. That cannot be guaranteed for every
  message: read the file before sharing it. Nothing is sent anywhere.

## On a phone

<figure class="wide"><a href="/deckha/editor/phone.webp" title="Open the full picture"><img class="shot narrow" src="/deckha/editor/phone.webp" alt="The web editor on a phone, showing the whole deck" width="780" height="1688" loading="lazy" /></a><figcaption>The same editor on a narrow screen.</figcaption></figure>

## Moving and copying

- *⋯* beside the title of a key, button or knob has *Move to…* and *Copy to…*: then choose the
  destination, on this or another page. Moving onto a used place swaps the two. Copying keeps going,
  so one control can be put in several places, until *Done*.
- Dragging does the same as *Move to…* (holding over a page tab opens that page), and ⌘/Ctrl+C and V
  copy and paste.
- *Undo*, beside the deck, takes back the last move, copy, removal or page change. It is one step,
  and is refused if `keys.yaml` has changed since.
- A page can be duplicated or moved left and right from the *⋯* beside its tab; tabs can also be
  dragged. The first page stays first, and the Back key of a sub-page stays where it is.
- A control moved in the file takes the comments inside its block with it; comments above it stay.
