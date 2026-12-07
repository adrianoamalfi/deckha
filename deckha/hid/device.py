"""The physical D200X, driven through hidapi."""

from __future__ import annotations

import io
import logging
import threading
import time
from collections.abc import Callable, Mapping
from typing import Protocol

from PIL import Image

from deckha.hid import backend, protocol
from deckha.hid.detect import DeckInterface, find_decks
from deckha.hid.layout import LCD_KEYS, WIDE_KEY, WIDE_SIZE
from deckha.hid.protocol import Command
from deckha.hid.transport import EventEmitter

logger = logging.getLogger(__name__)

PROTOCOL_INTERFACE = 0
_POLL_SECONDS = 0.01
_UNKNOWN_EVERY = 60.0  # seconds between two lines about reports nobody understands


class DeckNotAvailableError(RuntimeError):
    pass


class Channel(Protocol):
    def read(self) -> bytes: ...

    def write(self, data: bytes) -> int: ...

    def close(self) -> None: ...


class HidChannel:
    """A non-blocking hidapi handle."""

    def __init__(self, path: bytes) -> None:
        self._handle = backend.load().device()
        self._handle.open_path(path)
        self._handle.set_nonblocking(1)

    def read(self) -> bytes:
        return bytes(self._handle.read(protocol.PACKET_SIZE))

    def write(self, data: bytes) -> int:
        return self._handle.write(data)

    def close(self) -> None:
        self._handle.close()


class DeckDevice(EventEmitter):
    def __init__(
        self,
        find: Callable[[], list[DeckInterface]] | None = None,
        opener: Callable[[bytes], Channel] = HidChannel,
        clock_interval: float = 1.0,
    ) -> None:
        super().__init__()
        self._find = find
        self._opener = opener
        self._clock_interval = clock_interval
        self._channel: Channel | None = None
        # hidapi handles are not thread safe, and an upload must not be interleaved.
        self._io_lock = threading.RLock()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._window_picture = False
        self._beat = 0.0  # when the deck thread last went round
        self.connected = False
        self.reports = 0  # received from the deck since the start
        self._unknown = 0  # not understood, and not yet written about
        self._unknown_at = float("-inf")

    def silence(self) -> float:
        """Seconds the deck thread has been stuck; it goes round many times a second."""
        if not (self.connected and self._worker):
            return 0.0
        return time.monotonic() - self._beat

    def available(self) -> bool:
        """Whether a D200X with the protocol interface is on USB now."""
        return any(i.interface == PROTOCOL_INTERFACE for i in (self._find or find_decks)())

    def open(self) -> dict:
        interfaces = (self._find or find_decks)()
        path = next((i.path for i in interfaces if i.interface == PROTOCOL_INTERFACE), None)
        if path is None:
            raise DeckNotAvailableError("No D200X found on USB.")
        try:
            self._channel = self._opener(path)
        except OSError as e:
            raise DeckNotAvailableError(f"Cannot open the D200X: {e}") from e
        self.connected = True
        self._window_picture = False
        try:
            self._send(protocol.build_packet(Command.ENABLE_INPUT))
            self._send(protocol.build_packet(Command.GET_INFO))
        except OSError as e:
            self.close()
            raise DeckNotAvailableError(f"Cannot talk to the D200X: {e}") from e
        self._stop.clear()
        self._beat = time.monotonic()
        self._worker = threading.Thread(target=self._run, name="deck-io", daemon=True)
        self._worker.start()
        return {"model": "D200X"}

    def close(self) -> None:
        self._stop.set()
        if self._worker:
            self._worker.join(timeout=2)
            self._worker = None
        with self._io_lock:
            if self._channel:
                self._channel.close()
                self._channel = None
        self.connected = False

    def set_brightness(self, level: int) -> None:
        level = max(0, min(100, int(level)))
        self._send(protocol.build_packet(Command.SET_BRIGHTNESS, str(level).encode()))

    def set_key_images(self, images: Mapping[int, bytes]) -> None:
        """Replace every key; keys without an image are blanked."""
        layout: dict[int, bytes | None] = {key: images.get(key) for key in range(LCD_KEYS)}
        # Overwrite any stale picture behind the clock in the wide window.
        layout[WIDE_KEY] = images.get(WIDE_KEY) or _black_window()
        with self._io_lock:
            self._window_picture = WIDE_KEY in images
            self._upload(Command.SET_KEYS, layout)

    def set_key_image(self, key: int, png_data: bytes) -> None:
        self._upload(Command.UPDATE_KEYS, {key: png_data})

    def update_keys(self, images: Mapping[int, bytes]) -> None:
        """Replace several keys at once, leaving the others and the wide window alone."""
        if images:
            self._upload(Command.UPDATE_KEYS, images)

    def set_window(self, png_data: bytes | None) -> None:
        """Show a picture in the wide window, or None to give it back to the clock."""
        with self._io_lock:
            if png_data is None and not self._window_picture:
                return
            # In clock mode a picture stays under the digits, so it has to be blanked.
            self._upload(Command.UPDATE_KEYS, {WIDE_KEY: png_data or _black_window()})
            self._window_picture = png_data is not None
            self._send_window_mode()

    def _send_window_mode(self) -> None:
        with self._io_lock:
            build = protocol.background_payload if self._window_picture else protocol.clock_payload
            payload = build(time.strftime("%H:%M:%S"))
            self._send(protocol.build_packet(Command.SET_CLOCK_WINDOW, payload))

    def _upload(self, command: Command, images: Mapping[int, bytes | None]) -> None:
        self._send(*protocol.split_upload(command, protocol.build_keys_zip(images)))

    def _send(self, *packets: bytes) -> None:
        with self._io_lock:
            if not self._channel:
                raise OSError("D200X is not open")
            for packet in packets:
                report = b"\x00" + packet  # report ID 0, stripped by the USB stack
                written = self._channel.write(report)
                if written != len(report):
                    raise OSError(f"D200X write failed ({written}/{len(report)} bytes)")

    def _run(self) -> None:
        next_clock = 0.0
        try:
            while not self._stop.is_set():
                self._beat = time.monotonic()
                if time.monotonic() >= next_clock:
                    next_clock = time.monotonic() + self._clock_interval
                    self._send_window_mode()
                with self._io_lock:
                    raw = self._channel.read() if self._channel else b""
                if not raw:
                    self._stop.wait(_POLL_SECONDS)
                    continue
                self.reports += 1
                self.emit("report", {"length": len(raw), "head": raw[:16].hex()})
                event = protocol.parse_report(raw)
                if event and event[0] == "unknown":
                    self._note_unknown(event[1]["report"])
                if event:
                    self.emit(*event)
        except (OSError, ValueError) as e:
            if not self._stop.is_set():
                logger.error("D200X connection lost: %s", e)
                self.connected = False
                self.emit("disconnected", {"reason": str(e)})

    def _note_unknown(self, report: str) -> None:
        self._unknown += 1
        if time.monotonic() - self._unknown_at >= _UNKNOWN_EVERY:
            logger.info("Unknown report from the deck (%d since last): %s", self._unknown, report)
            self._unknown, self._unknown_at = 0, time.monotonic()


def _black_window() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", WIDE_SIZE, "black").save(buffer, format="PNG")
    return buffer.getvalue()
