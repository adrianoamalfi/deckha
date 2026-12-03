"""Which hidapi module drives the deck on this platform."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Callable


def load(platform: str = sys.platform, importer: Callable = importlib.import_module):
    """On Linux `hid` goes through libusb; `hidraw` uses the kernel driver and /dev/hidraw."""
    return importer("hidraw" if platform.startswith("linux") else "hid")
