"""A line in the log now and then, to tell afterwards how a long run went."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from deckha.bridge.core import DeckBridge

logger = logging.getLogger(__name__)


def memory_mb() -> int | None:
    """The memory this process holds now, where the system tells (Linux)."""
    try:
        pages = int(Path("/proc/self/statm").read_text().split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return round(pages * os.sysconf("SC_PAGE_SIZE") / 1_048_576)


def line(bridge: DeckBridge, seconds: float, memory: int | None) -> str:
    ha = "online" if bridge.ha.online else "offline"
    text = f"Health: up {seconds / 3600:.1f} h, Home Assistant {ha}, connections lost: "
    text += str(bridge.ha_losses)
    if bridge.last_input is None:
        last = "none yet"
    else:
        last = f"last {(time.monotonic() - bridge.last_input) / 60:.0f} min ago"
    text += f", deck reports {bridge.deck.reports}, inputs {bridge.inputs} ({last})"
    return text if memory is None else f"{text}, memory {memory} MB"


async def report(bridge: DeckBridge, every: float = 3600) -> None:
    started = time.monotonic()
    while True:
        await asyncio.sleep(every)
        logger.info(line(bridge, time.monotonic() - started, memory_mb()))
