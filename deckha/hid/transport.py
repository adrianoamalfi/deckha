"""The interface the bridge needs from a deck, real or simulated.

Events and their payloads:
  key_down / key_up       {"key": 0..13}            (13 is the wide window)
  button_down / button_up {"button": 0..1}
  dial_down / dial_up     {"dial": 0..2}
  dial_rotate             {"dial": 0..2, "direction": -1 | 1, "held": bool}
  device_info             {"info": str}
  disconnected            {"reason": str}
  unknown                 {"report": hex str}
  report                  {"length": int, "head": hex str}   (every raw report, physical deck only)
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Protocol

logger = logging.getLogger(__name__)


class DeckTransport(Protocol):
    connected: bool
    reports: int  # received since the start

    def available(self) -> bool: ...

    def open(self) -> dict: ...

    def close(self) -> None: ...

    def silence(self) -> float: ...

    def set_brightness(self, level: int) -> None: ...

    def set_key_images(self, images: Mapping[int, bytes]) -> None: ...

    def set_key_image(self, key: int, png_data: bytes) -> None: ...

    def update_keys(self, images: Mapping[int, bytes]) -> None: ...

    def set_window(self, png_data: bytes | None) -> None: ...

    def on(self, event: str, callback: Callable[[dict], None]) -> None: ...


class EventEmitter:
    """Callback registry shared by deck implementations."""

    def __init__(self) -> None:
        self._callbacks: dict[str, list[Callable[[dict], None]]] = {}

    def on(self, event: str, callback: Callable[[dict], None]) -> None:
        self._callbacks.setdefault(event, []).append(callback)

    def emit(self, event: str, data: dict) -> None:
        for callback in self._callbacks.get(event, []):
            try:
                callback(data)
            except Exception:
                logger.exception("Callback error for %s", event)
