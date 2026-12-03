"""Telling the service manager that DeckHA is still working, so that a frozen one is restarted."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from collections.abc import Callable, Mapping

logger = logging.getLogger(__name__)


class Watchdog:
    def __init__(self, address: str, every: float) -> None:
        # A leading "@" stands for the zero byte of an abstract socket address.
        self.address = "\0" + address[1:] if address.startswith("@") else address
        self.every = every

    async def run(self, healthy: Callable[[], bool]) -> None:
        """Report for as long as healthy() says so; silence is what gets DeckHA restarted."""
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.setblocking(False)
            complained = False
            while True:
                if healthy():
                    complained = False
                    try:
                        channel.sendto(b"WATCHDOG=1", self.address)
                    except OSError as error:
                        logger.warning("Cannot reach the service watchdog: %s", error)
                elif not complained:
                    complained = True
                    logger.error("DeckHA has stopped working: waiting to be restarted")
                await asyncio.sleep(self.every)


def from_environment(environ: Mapping[str, str] = os.environ) -> Watchdog | None:
    """The watchdog systemd asks for, if this process runs under one."""
    address = environ.get("NOTIFY_SOCKET")
    try:
        limit = int(environ.get("WATCHDOG_USEC", "")) / 1_000_000
    except ValueError:
        return None
    return Watchdog(address, limit / 2) if address and limit > 0 else None
