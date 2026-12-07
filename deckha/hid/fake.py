"""An in-memory deck for development and tests without hardware."""

from __future__ import annotations

from collections.abc import Mapping

from deckha.hid.transport import EventEmitter


class FakeDeck(EventEmitter):
    def __init__(self) -> None:
        super().__init__()
        self.connected = False
        self.brightness: int | None = None
        self.images: dict[int, bytes] = {}
        self.window: bytes | None = None  # None: the clock
        self.silent_for = 0.0
        self.reports = 0

    def silence(self) -> float:
        return self.silent_for

    def available(self) -> bool:
        return True

    def open(self) -> dict:
        self.connected = True
        return {"model": "fake"}

    def close(self) -> None:
        self.connected = False

    def set_brightness(self, level: int) -> None:
        self._require_open()
        self.brightness = max(0, min(100, level))

    def set_key_images(self, images: Mapping[int, bytes]) -> None:
        self._require_open()
        self.images = dict(images)

    def set_key_image(self, key: int, png_data: bytes) -> None:
        self._require_open()
        self.images[key] = png_data

    def update_keys(self, images: Mapping[int, bytes]) -> None:
        self._require_open()
        self.images.update(images)

    def set_window(self, png_data: bytes | None) -> None:
        self._require_open()
        self.window = png_data

    def press_key(self, key: int) -> None:
        self.emit("key_down", {"key": key})

    def rotate_dial(self, dial: int, direction: int) -> None:
        self.emit("dial_rotate", {"dial": dial, "direction": direction})

    def press_dial(self, dial: int) -> None:
        self.emit("dial_down", {"dial": dial})

    def press_button(self, button: int) -> None:
        self.emit("button_down", {"button": button})

    def release_key(self, key: int) -> None:
        self.emit("key_up", {"key": key})

    def release_dial(self, dial: int) -> None:
        self.emit("dial_up", {"dial": dial})

    def release_button(self, button: int) -> None:
        self.emit("button_up", {"button": button})

    def _require_open(self) -> None:
        if not self.connected:
            raise RuntimeError("Device not open")
