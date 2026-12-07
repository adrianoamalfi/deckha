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
    "alarm_control_panel": ("shield-lock", "shield-off-outline", "cancel"),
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


# device class -> (icon when on, icon when off) of what a key only reads
_READINGS = {
    "door": ("door-open", "door-closed"),
    "window": ("window-open", "window-closed"),
    "garage_door": ("garage-open", "garage"),
    "opening": ("door-open", "door-closed"),
    "motion": ("motion-sensor", "motion-sensor-off"),
    "moving": ("motion-sensor", "motion-sensor-off"),
    "occupancy": ("home-account", "home-outline"),
    "presence": ("home-account", "home-outline"),
    "smoke": ("smoke-detector-variant-alert", "smoke-detector-variant"),
    "gas": ("gas-cylinder", "gas-cylinder"),
    "carbon_monoxide": ("molecule-co", "molecule-co"),
    "moisture": ("water-alert", "water-off"),
    "problem": ("alert-circle", "check-circle-outline"),
    "safety": ("shield-alert", "shield-check"),
    "tamper": ("alert", "shield-check"),
    "battery": ("battery-alert", "battery"),
    "connectivity": ("lan-connect", "lan-disconnect"),
    "lock": ("lock-open-variant", "lock"),
    "plug": ("power-plug", "power-plug-off"),
    "vibration": ("vibrate", "vibrate-off"),
    "cold": ("snowflake", "snowflake-off"),
    "heat": ("fire", "fire-off"),
    "temperature": ("thermometer", "thermometer"),
    "humidity": ("water-percent", "water-percent"),
    "power": ("flash", "flash"),
    "energy": ("lightning-bolt", "lightning-bolt"),
    "illuminance": ("brightness-5", "brightness-5"),
    "co2": ("molecule-co2", "molecule-co2"),
    "pressure": ("gauge", "gauge"),
    "voltage": ("sine-wave", "sine-wave"),
    "current": ("current-ac", "current-ac"),
    "signal_strength": ("wifi", "wifi"),
}
# a number of the same class is a measure, not an alarm: the icons above are those of a detector
_MEASURES = {"battery": "battery", "moisture": "water-percent"}
_READ_DOMAINS = {
    "binary_sensor": ("checkbox-marked-circle", "checkbox-blank-circle-outline"),
    "person": ("account", "account-arrow-right"),
    "device_tracker": ("account", "account-arrow-right"),
    "select": ("format-list-bulleted", "format-list-bulleted"),
    "input_select": ("format-list-bulleted", "format-list-bulleted"),
    "sun": ("white-balance-sunny", "weather-night"),
    "weather": ("weather-partly-cloudy", "weather-partly-cloudy"),
}


def has_domain_icons(domain: str) -> bool:
    """Whether the icons of this kind of entity are its own already (a light, a lock…)."""
    return domain in _DOMAINS


def reading_icon(domain: str, device_class: str | None, on: bool) -> str:
    """The icon of a key that only reads an entity, by what it measures or detects."""
    if domain == "sensor" and device_class in _MEASURES:
        return PREFIX + _MEASURES[device_class]
    pair = (
        _READINGS.get(device_class or "") or _READ_DOMAINS.get(domain) or ("eye", "eye-off-outline")
    )
    return PREFIX + pair[0 if on else 1]
