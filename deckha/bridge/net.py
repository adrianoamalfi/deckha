"""Where this host can be reached on the home network."""

from __future__ import annotations

import socket


def lan_address() -> str | None:
    """The address the host would use towards the network; None while there is none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # picks the route: nothing is sent over UDP
            address = probe.getsockname()[0]
        except OSError:
            return None
    return None if address.startswith(("127.", "0.")) else address


def editor_url(host: str, port: int) -> str | None:
    """The address to type in a browser to reach the web editor."""
    if host in ("", "0.0.0.0", "::"):
        host = lan_address()
    elif ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}" if host else None
