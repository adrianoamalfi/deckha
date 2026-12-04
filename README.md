# DeckHA

**Open-source control deck for Home Assistant.**

DeckHA is independent software that connects the Ulanzi D200X to Home Assistant. Ulanzi lists 14
customizable LCD keys and a 5.5-inch screen. Its visible control layout has 13 square LCD keys plus
one wide, pressable key/display: 14 controls total. DeckHA **v0.1.0 handles all 14**, three knobs
and two buttons. A Raspberry Pi runs it, so no computer has to stay on.

**Latest release: [v0.1.0 Alpha](https://github.com/adrianoamalfi/deckha/releases/tag/v0.1.0).**
DeckHA is not affiliated with or endorsed by Ulanzi or Home Assistant.

Ulanzi's [D200X product page](https://www.ulanzi.de/it/products/d200x-creative-deck?variant=42163985940535)
lists the hardware specifications and product photos.

[Website](https://adrianoamalfi.github.io/deckha/) · [Documentation](https://adrianoamalfi.github.io/deckha/docs/) ·
[Changelog](CHANGELOG.md)

![The first page of the deck as DeckHA draws it: lamps and fan on, heating and speaker with level bars, readings in the wide window](site/public/deck/board-home.png)

> **Alpha.** v0.1.0 has been used with a real D200X, a Raspberry Pi 3 and Home Assistant. The remaining
> release checks are a fresh SD-card installation, a longer continuous run, and Raspberry Pi models
> beyond the Pi 3: see [release status](https://adrianoamalfi.github.io/deckha/docs/status/).

## What you can do with it

- **See the real state.** Keys show what Home Assistant reports, including waiting, failed,
  unavailable and offline.
- **Turn a knob** to dim a lamp, raise the volume, set the temperature or move a blind, and watch the
  value on the wide window.
- **Organise pages** and sub-pages, and see the clock, your readings or what is playing.
- **Set it up in your browser.** No file needs to be edited, and you can still edit it by hand.
- **Let automations speak up** with notices, pages and highlighted keys.
- **Stay safe.** Unlocking, alarm panels, opening valves and opening garage, gate or door covers are
  refused unless the control asks you to hold it. Scenes and scripts are not inspected.

![The web editor: the deck on the left, the settings of the Desk key on the right](site/public/editor/key.webp)

The pictures are drawn by DeckHA itself from invented data.

## What you need

- Ulanzi D200X (tested with firmware 5.3.6)
- Raspberry Pi 3 with a current 64-bit Raspberry Pi OS (tested: Pi 3 Model B, Debian 13 based)
- A good power supply for the Pi (official Pi 3 supply: 5.1 V, 2.5 A)
- Home Assistant reachable over the network

The deck's protocol is reverse engineered and not endorsed by Ulanzi. Close Ulanzi Studio while
DeckHA is running.

## Install

On the Raspberry Pi:

```bash
sudo apt update && sudo apt install -y git
```

```bash
git clone --branch v0.1.0 --depth 1 https://github.com/adrianoamalfi/deckha.git
cd deckha
sudo ./install.sh
```

The first time, the deck then shows the address of the web editor. Open it, sign in, paste a Home
Assistant access token and choose your keys. If the Home Assistant URL starts with `http://`, the
token travels unencrypted. Keep DeckHA and Home Assistant on your trusted local network; do not
expose the editor to the internet.

## Documentation

- [Getting started](https://adrianoamalfi.github.io/deckha/docs/getting-started/): installation, upgrades, logs
- [Web editor](https://adrianoamalfi.github.io/deckha/docs/web-editor/) and [configuration file](https://adrianoamalfi.github.io/deckha/docs/configuration/)
- [Keys](https://adrianoamalfi.github.io/deckha/docs/keys/), [knobs](https://adrianoamalfi.github.io/deckha/docs/knobs/), [pages](https://adrianoamalfi.github.io/deckha/docs/pages/), [wide window](https://adrianoamalfi.github.io/deckha/docs/wide-window/)
- [Screen rest and automatic pages](https://adrianoamalfi.github.io/deckha/docs/rest/), [orders from automations](https://adrianoamalfi.github.io/deckha/docs/automations/)
- [Safety](https://adrianoamalfi.github.io/deckha/docs/safety/), [troubleshooting](https://adrianoamalfi.github.io/deckha/docs/troubleshooting/), [development](https://adrianoamalfi.github.io/deckha/docs/development/)

## Development

Requires Python 3.11+. Tests need neither a deck nor Home Assistant.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

pytest
ruff check .
```

The website is in `site/`; see the [development page](https://adrianoamalfi.github.io/deckha/docs/development/).

## Protocol references

- [redphx/strmdck](https://github.com/redphx/strmdck)
- [doitian/ulanzi-studio-niri](https://github.com/doitian/ulanzi-studio-niri)
- [racerxdl/ulanzi-d200-linux](https://github.com/racerxdl/ulanzi-d200-linux)

## License

MIT. DeckHA bundles the [Inter](https://github.com/rsms/inter) font and
[Material Design Icons](https://pictogrammers.com/library/mdi/) under their own licences, see
[`deckha/assets/`](deckha/assets/README.md).

## Author

Made by [Adriano Amalfi](https://adrianoamalfi.com). I built DeckHA because I wanted real keys and
knobs for my home, without reaching for a phone or leaving a computer on.
