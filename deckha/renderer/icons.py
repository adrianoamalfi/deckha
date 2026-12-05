"""Material Design Icons, the set Home Assistant uses, and the choice of a key's icon."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_FILE = ASSETS / "materialdesignicons.ttf"
PREFIX = "mdi:"

# domain -> (icon when on or stateless, icon when off, icon when unavailable)
_DOMAINS = {
    "light": ("lightbulb", "lightbulb-outline", "lightbulb-off-outline"),
    "switch": ("toggle-switch", "toggle-switch-off-outline", "cancel"),
    "input_boolean": ("toggle-switch", "toggle-switch-off-outline", "cancel"),
    "fan": ("fan", "fan-off", "cancel"),
    "number": ("counter", "counter", "cancel"),
    "input_number": ("counter", "counter", "cancel"),
    "cover": ("window-shutter-open", "window-shutter", "cancel"),
    "lock": ("lock-open-variant", "lock", "cancel"),
    "climate": ("thermostat", "thermostat", "cancel"),
    "media_player": ("play-pause", "play-pause", "cancel"),
    "vacuum": ("robot-vacuum", "robot-vacuum", "cancel"),
    "automation": ("robot", "robot-off-outline", "cancel"),
    "scene": ("palette", "palette-outline", "cancel"),
    "script": ("script-text-play", "script-text-play-outline", "cancel"),
    "button": ("gesture-tap-button", "gesture-tap-button", "cancel"),
    "input_button": ("gesture-tap-button", "gesture-tap-button", "cancel"),
}
_FALLBACK = ("toggle-switch", "toggle-switch-off-outline", "cancel")
# These views describe a problem or a wait: they replace the key's own icon.
_VIEW_ICONS = {
    "pending": "timer-sand",
    "error": "alert-circle",
    "missing": "help-box-outline",
    "offline": "lan-disconnect",
    "hold": "gesture-tap-hold",
    "starting": "progress-clock",
}


@cache
def _codepoints() -> dict[str, int]:
    return json.loads((ASSETS / "materialdesignicons.json").read_text(encoding="utf-8"))


def exists(name: str) -> bool:
    return name in _codepoints()


def search(part: str, limit: int) -> list[str]:
    """Names containing the text, those starting with it first."""
    found = [name for name in _codepoints() if part in name]
    return sorted(found, key=lambda name: (not name.startswith(part), len(name), name))[:limit]


def glyph(name: str) -> str:
    return chr(_codepoints()[name])


def known(reference: object) -> str | None:
    """The reference itself if it is an mdi: name of the bundled set, else None."""
    if isinstance(reference, str) and reference.startswith(PREFIX):
        return reference if exists(reference.removeprefix(PREFIX)) else None
    return None


def default_names() -> set[str]:
    return {name for names in (*_DOMAINS.values(), _FALLBACK) for name in names} | set(
        _VIEW_ICONS.values()
    )


def choose(domain: str, view: str, configured: str | None, entity: str | None) -> str | None:
    """An icon name of the bundled set, or the path of the user's image file."""
    if view in _VIEW_ICONS:
        return _VIEW_ICONS[view]
    if configured and not configured.startswith(PREFIX):
        return configured
    if own := known(configured) or known(entity):
        return own.removeprefix(PREFIX)
    if not domain:
        return None
    on, off, unavailable = _DOMAINS.get(domain, _FALLBACK)
    return {"off": off, "unavailable": unavailable}.get(view, on)
