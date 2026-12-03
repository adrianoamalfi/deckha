"""Read-only USB discovery: lists the deck's HID interfaces without opening them."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from deckha.hid import backend

VENDOR_ID = 0x2207
PRODUCT_ID = 0x0019


@dataclass(frozen=True)
class DeckInterface:
    path: bytes
    interface: int
    usage_page: int
    usage: int
    product: str


def find_decks(enumerate_fn: Callable[[int, int], list[dict]] | None = None) -> list[DeckInterface]:
    entries = (enumerate_fn or backend.load().enumerate)(VENDOR_ID, PRODUCT_ID)
    found = [
        DeckInterface(
            path=e["path"],
            interface=e["interface_number"],
            usage_page=e["usage_page"],
            usage=e["usage"],
            product=e["product_string"],
        )
        for e in entries
    ]
    return sorted(found, key=lambda d: (d.interface, d.usage_page, d.usage))
