"""Guided hardware check: numbered keys, brightness steps, input log. No Home Assistant."""

from __future__ import annotations

import io
import threading
import time

from PIL import Image, ImageDraw, ImageFont

from deckha.hid.layout import KEY_SIZE, LCD_KEYS
from deckha.hid.transport import DeckTransport

EVENTS = (
    "key_down", "key_up", "button_down", "button_up", "dial_down", "dial_up", "dial_rotate",
    "device_info", "unknown", "disconnected", "report",
)  # fmt: skip


def numbered_key(number: int) -> bytes:
    image = Image.new("RGB", KEY_SIZE, (20, 60, 120))
    draw = ImageDraw.Draw(image)
    draw.rectangle((4, 4, KEY_SIZE[0] - 5, KEY_SIZE[1] - 5), outline="white", width=4)
    center = (KEY_SIZE[0] / 2, KEY_SIZE[1] / 2)
    draw.text(center, str(number), fill="white", anchor="mm", font=ImageFont.load_default(size=96))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def run_deck_test(deck: DeckTransport, seconds: float) -> None:
    lost = threading.Event()
    start = time.monotonic()

    def log(message: str) -> None:
        print(f"{time.monotonic() - start:7.2f}s {message}", flush=True)

    for name in EVENTS:
        deck.on(name, lambda data, name=name: log(f"{name} {data}"))
    deck.on("disconnected", lambda data: lost.set())

    deck.open()
    try:
        deck.set_key_images({key: numbered_key(key) for key in range(LCD_KEYS)})
        log("sent keys numbered 0-12")
        pause = min(3.0, seconds / 10)
        for level in (10, 100, 60):
            lost.wait(pause)
            deck.set_brightness(level)
            log(f"brightness {level}")
        log("press keys, buttons and knobs; turn knobs both ways")
        lost.wait(max(0.0, seconds - (time.monotonic() - start)))
    finally:
        deck.close()
        log("done")
