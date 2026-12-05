---
title: Development
description: Run the tests, understand the code, find the protocol references.
---


The source, the [issues](https://github.com/adrianoamalfi/deckha/issues) and pull requests are on
[GitHub](https://github.com/adrianoamalfi/deckha). For a larger change, open an issue first.

## Set up

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

pytest
ruff check .
deckha --detect
```

Tests need neither a deck nor Home Assistant: `deckha.hid.fake.FakeDeck` simulates the former and
the test fixtures simulate the latter.

On every push and pull request GitHub runs the tests and `ruff` on Python 3.11 and 3.13,
`shellcheck` on the shell scripts and a syntax check of the editor's JavaScript. What changes
between versions is written in the
[changelog](https://github.com/adrianoamalfi/deckha/blob/main/CHANGELOG.md).

## Website

The front page and the documentation live in `site/` (Astro and Starlight, Node.js 22 or later):

```bash
cd site
npm ci
npm run dev
```

`npm run build && npm run check` builds it and looks for broken links and for anything loaded from
another host. The pictures are made by DeckHA itself on invented data, with Chrome for the editor
screenshots:

```bash
PYTHONPATH=.:tests .venv/bin/python site/scripts/render_images.py
```

## Hardware check

```bash
deckha --test-deck --seconds 60
```

Shows numbered keys, changes the brightness and prints every key, button and knob event. It does
not contact Home Assistant.

## Architecture

```
deckha
├── cli.py          command line
├── web/            the web editor: pairing, HTTP interface, safe writes to keys.yaml
├── bridge/         configuration and key ↔ entity mapping
├── ha/             Home Assistant client (REST + WebSocket)
├── hid/            deck interface, simulated deck, USB detection
├── renderer/       key images (Pillow)
└── assets/         bundled font and icons
```

## Protocol references

- [redphx/strmdck](https://github.com/redphx/strmdck)
- [doitian/ulanzi-studio-niri](https://github.com/doitian/ulanzi-studio-niri)
- [racerxdl/ulanzi-d200-linux](https://github.com/racerxdl/ulanzi-d200-linux)

## Licence

MIT. DeckHA bundles the [Inter](https://github.com/rsms/inter) font and
[Material Design Icons](https://pictogrammers.com/library/mdi/) under their own licences, see
[`deckha/assets/`](https://github.com/adrianoamalfi/deckha/blob/main/deckha/assets/README.md).
