"""CLI entry point for DeckHA."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
from pathlib import Path

from deckha import __version__, report
from deckha.bridge import health, watchdog
from deckha.bridge.config import DEFAULT_CONFIG_PATH, BridgeConfig
from deckha.bridge.core import DeckBridge
from deckha.bridge.net import editor_url
from deckha.diagnostics import run_deck_test
from deckha.ha.client import HAAuthError, HAError, fetch_states
from deckha.hid.detect import find_decks
from deckha.hid.device import DeckDevice, DeckNotAvailableError
from deckha.hid.transport import DeckTransport
from deckha.web.server import WebEditor

logger = logging.getLogger(__name__)

EXIT_NO_DECK = 2
EXIT_BAD_TOKEN = 3
_LISTED_DOMAINS = ("light", "switch", "input_boolean")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="deckha",
        description="Bridge Ulanzi D200X to Home Assistant on Raspberry Pi",
    )
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to keys.yaml config (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--detect",
        action="store_true",
        help="List the D200X USB interfaces (read-only) and exit",
    )
    parser.add_argument(
        "--test-deck",
        action="store_true",
        help="Hardware check: numbered keys, brightness steps, input log (no Home Assistant)",
    )
    parser.add_argument(
        "--seconds", type=float, default=120, help="Duration of --test-deck (default: 120)"
    )
    parser.add_argument(
        "--list-entities",
        action="store_true",
        help="Print the ids and names of lights, switches and toggle helpers, then exit",
    )
    parser.add_argument(
        "--web-port", type=int, default=8080, help="Port of the web editor, 0 to turn it off"
    )
    parser.add_argument("--web-host", default="0.0.0.0", help="Address the web editor listens on")
    args = parser.parse_args()

    if args.detect:
        sys.exit(_detect())

    if args.test_deck:
        sys.exit(_test_deck(args.seconds))

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    memory = report.LogMemory()
    logging.getLogger().addHandler(memory)

    try:
        config = BridgeConfig.load(args.config)
        if args.list_entities or not args.web_port:
            config.require_connection()  # with the web editor it can be provided later
    except FileNotFoundError:
        print(f"Error: config file not found: {args.config}", file=sys.stderr)
        print(f"\nCreate a config file at {args.config} or pass -c /path/to/keys.yaml")
        print("See: https://github.com/adrianoamalfi/deckha#configuration")
        sys.exit(1)
    except Exception as e:
        print(f"Error loading config: {e}", file=sys.stderr)
        sys.exit(1)

    if args.list_entities:
        sys.exit(_list_entities(config))

    bridge = DeckBridge(config)
    editor = None
    if args.web_port:
        editor = WebEditor(
            bridge, args.config, host=args.web_host, port=args.web_port, memory=memory
        )
    try:
        lost = asyncio.run(_run(bridge, editor))
    except DeckNotAvailableError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(EXIT_NO_DECK)
    except HAAuthError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(EXIT_BAD_TOKEN)
    except ValueError as e:
        print(f"Error loading config: {e}", file=sys.stderr)
        sys.exit(1)
    # A lost deck is an error so that the service manager starts a fresh process.
    sys.exit(1 if lost else 0)


def _test_deck(seconds: float) -> int:
    try:
        run_deck_test(DeckDevice(), seconds)
    except DeckNotAvailableError as e:
        print(f"Error: {e}", file=sys.stderr)
        return EXIT_NO_DECK
    except KeyboardInterrupt:
        pass
    return 0


def _list_entities(config: BridgeConfig) -> int:
    try:
        states = asyncio.run(fetch_states(config.ha_url, config.ha_token))
    except HAAuthError as e:
        print(f"Error: {e}", file=sys.stderr)
        return EXIT_BAD_TOKEN
    except HAError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    for state in sorted(states, key=lambda s: s["entity_id"]):
        entity_id = state["entity_id"]
        if entity_id.split(".")[0] in _LISTED_DOMAINS:
            name = str(state.get("attributes", {}).get("friendly_name", ""))
            print(f"{entity_id}\t{''.join(c for c in name if c.isprintable())}")
    return 0


def _detect() -> int:
    decks = find_decks()
    if not decks:
        print("No D200X found on USB.", file=sys.stderr)
        return 1
    for d in decks:
        print(
            f"{d.product}: interface {d.interface}, "
            f"usage page 0x{d.usage_page:02x}, usage 0x{d.usage:02x}"
        )
    return 0


_DECK_POLL_SECONDS = 2.0


async def _wait_for_deck(
    deck: DeckTransport, stop_event: asyncio.Event, poll: float = _DECK_POLL_SECONDS
) -> bool:
    """Wait until a D200X is on USB; False if a stop arrived first.

    A missing deck is said once, and again when it is back: restarting the service every few seconds
    would fill the journal, which lives on the SD card.
    """
    if deck.available():
        return True
    logger.warning("No D200X found on USB: waiting for it to be connected")
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), poll)
        except TimeoutError:
            if deck.available():
                logger.info("D200X found on USB")
                return True
    return False


async def _run(bridge: DeckBridge, editor: WebEditor | None = None) -> bool:
    """Run until a signal arrives or the deck disappears; True in the second case."""
    loop = asyncio.get_event_loop()
    stop_event = asyncio.Event()

    lost = False

    def _signal_handler() -> None:
        stop_event.set()

    def _deck_lost(data: dict) -> None:
        nonlocal lost
        lost = True
        loop.call_soon_threadsafe(stop_event.set)

    failures: list[Exception] = []
    background: list[asyncio.Task] = []

    def _fatal(error: Exception) -> None:
        failures.append(error)
        stop_event.set()

    bridge.deck.on("disconnected", _deck_lost)
    bridge.on_fatal = _fatal

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _signal_handler)

    if editor:
        bridge.editor_address = lambda: editor_url(editor.host, editor.port)
        editor.on_restart = stop_event.set

    try:
        alive = watchdog.from_environment()
        if alive:
            background.append(asyncio.create_task(alive.run(bridge.healthy)))
        if not await _wait_for_deck(bridge.deck, stop_event):
            return False  # stopped while the deck was missing
        await bridge.start()
        background.append(asyncio.create_task(health.report(bridge)))
        if editor and not await editor.start():
            bridge.editor_address = None
            # Without the editor nobody could fix a bad connection setting: stop and say so.
            bridge.config.require_connection()
            if bridge.problem == "token":
                raise HAAuthError
        await stop_event.wait()
    finally:
        if editor:
            await editor.stop()
        await bridge.stop()
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)
    if failures:
        raise failures[0]
    return lost


if __name__ == "__main__":
    main()
