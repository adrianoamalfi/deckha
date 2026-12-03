"""What turning a knob adjusts, for each kind of entity."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_DEFAULT_STEPS = {"light": 5, "media_player": 5, "climate": 0.5, "cover": 10}


@dataclass(frozen=True)
class Level:
    """The adjustable value of an entity, in the unit shown to the user."""

    domain: str
    value: float
    minimum: float
    maximum: float
    step: float
    active: bool

    def turned(self, direction: int, times: int = 1, start: float | None = None) -> float:
        base = self.value if start is None else start
        value = max(self.minimum, min(self.maximum, base + direction * times * self.step))
        return round(value, 2) if self.domain == "climate" else round(value)

    def command(self, value: float) -> tuple[str, dict[str, Any]]:
        if self.domain == "light":
            return ("turn_on", {"brightness_pct": value}) if value else ("turn_off", {})
        if self.domain == "media_player":
            return "volume_set", {"volume_level": round(value / 100, 2)}
        if self.domain == "climate":
            return "set_temperature", {"temperature": value}
        return "set_cover_position", {"position": value}

    def text(self, value: float) -> str:
        if self.domain == "climate":
            return f"{value:g}°"
        if self.domain == "light" and not value:
            return "OFF"
        return f"{value:g}%"

    def fraction(self, value: float) -> float:
        span = self.maximum - self.minimum
        return max(0.0, min(1.0, (value - self.minimum) / span)) if span else 0.0


def read(domain: str, state: dict, step: float | None = None) -> Level | None:
    """The entity's level, or None if it has nothing a knob can adjust."""
    if domain not in _DEFAULT_STEPS or state["state"] == "unavailable":
        return None
    attributes = state.get("attributes", {})
    minimum, maximum = 0.0, 100.0
    active = state["state"] != "off"
    default = _DEFAULT_STEPS[domain]
    if domain == "light":
        if not _dimmable(attributes):
            return None
        active = state["state"] == "on"
        brightness = _number(attributes.get("brightness"))
        if not active:
            value = 0
        else:
            value = 100 if brightness is None else max(1, round(brightness / 255 * 100))
    elif domain == "media_player":
        volume = _number(attributes.get("volume_level"))
        if volume is None:
            return None
        value = round(volume * 100)
    elif domain == "climate":
        value = _number(attributes.get("temperature"))
        if value is None:
            return None
        minimum = _number(attributes.get("min_temp")) or 7.0
        maximum = _number(attributes.get("max_temp")) or 35.0
        default = _number(attributes.get("target_temp_step")) or default
    else:
        value = _number(attributes.get("current_position"))
        if value is None:
            return None
        active = value > 0
    return Level(domain, value, minimum, maximum, step or default, active)


def may_have(domain: str, state: dict | None) -> bool:
    """Whether the entity could show a level at some time, even if it shows none now."""
    if domain not in _DEFAULT_STEPS:
        return False
    attributes = state.get("attributes", {}) if state else {}
    if domain == "light" and attributes.get("supported_color_modes"):
        return _dimmable(attributes)
    return True


def reached(domain: str, state: dict, target: float) -> bool:
    """Whether Home Assistant's state shows that the requested level took effect."""
    if domain == "light" and not target:
        return state["state"] == "off"
    if domain == "cover" and state["state"] in ("opening", "closing"):
        return True
    level = read(domain, state)
    if level is None or (domain == "light" and not level.active):
        return False
    tolerance = {"climate": 0.05, "cover": 2}.get(domain, 1)
    return abs(level.value - target) <= tolerance


def _dimmable(attributes: dict) -> bool:
    modes = attributes.get("supported_color_modes")
    if modes:
        return any(mode not in ("onoff", "unknown") for mode in modes)
    return _number(attributes.get("brightness")) is not None


def _number(value: object) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
