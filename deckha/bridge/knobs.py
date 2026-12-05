"""What turning a knob adjusts, for each kind of entity."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

NUMBERS = ("number", "input_number")
COLOR_TEMP = "color_temp"  # adjust: what a knob changes on a light instead of its brightness

# None: the entity says its own step.
_DEFAULT_STEPS = {
    "light": 5, "media_player": 5, "climate": 0.5, "cover": 10,
    "fan": 10, "number": 1, "input_number": 1,
}  # fmt: skip
_KELVIN_STEP = 100
_KELVIN_LIMITS = (2000, 6500)  # for a lamp that does not say
_FAN_SPEED = 1  # supported_features bit
_CLOSE_UNITS = ("%", "°", "°C", "°F")  # written against the number


@dataclass(frozen=True)
class Level:
    """The adjustable value of an entity, in the unit shown to the user."""

    domain: str
    value: float
    minimum: float
    maximum: float
    step: float
    active: bool
    adjust: str = ""  # COLOR_TEMP, or empty for what the entity's type usually means
    unit: str = ""

    def turned(self, direction: int, times: int = 1, start: float | None = None) -> float:
        base = self.value if start is None else start
        if self.domain == "fan":  # a few speeds: from one to the next, however they divide 100
            value = (round(base / self.step) + direction * times) * self.step
        else:
            value = base + direction * times * self.step
        value = max(self.minimum, min(self.maximum, value))
        if self.domain in NUMBERS:
            return _tidy(value)
        return round(value, 2) if self.domain == "climate" else round(value)

    def command(self, value: float) -> tuple[str, dict[str, Any]]:
        if self.adjust == COLOR_TEMP:
            return "turn_on", {"color_temp_kelvin": value}
        if self.domain in NUMBERS:
            return "set_value", {"value": value}
        if self.domain == "fan":
            return ("set_percentage", {"percentage": value}) if value else ("turn_off", {})
        if self.domain == "light":
            return ("turn_on", {"brightness_pct": value}) if value else ("turn_off", {})
        if self.domain == "media_player":
            return "volume_set", {"volume_level": round(value / 100, 2)}
        if self.domain == "climate":
            return "set_temperature", {"temperature": value}
        return "set_cover_position", {"position": value}

    def text(self, value: float) -> str:
        if self.adjust == COLOR_TEMP:
            return f"{value:g} K"
        if self.domain in NUMBERS:
            plain = f"{value:.6f}".rstrip("0").rstrip(".")
            if not self.unit:
                return plain
            return f"{plain}{self.unit}" if self.unit in _CLOSE_UNITS else f"{plain} {self.unit}"
        if self.domain == "climate":
            return f"{value:g}°"
        if self.domain in ("light", "fan") and not value:
            return "OFF"
        return f"{value:g}%"

    def fraction(self, value: float) -> float:
        span = self.maximum - self.minimum
        return max(0.0, min(1.0, (value - self.minimum) / span)) if span else 0.0


def read(
    domain: str, state: dict, step: float | None = None, adjust: str | None = None
) -> Level | None:
    """The entity's level, or None if it has nothing a knob can adjust."""
    if domain not in _DEFAULT_STEPS or state["state"] == "unavailable":
        return None
    if adjust == COLOR_TEMP:
        return _color_temperature(domain, state, step)
    if domain in NUMBERS:
        return _number_level(domain, state, step)
    attributes = state.get("attributes", {})
    minimum, maximum = 0.0, 100.0
    active = state["state"] != "off"
    default = _DEFAULT_STEPS[domain]
    if domain == "fan":
        if not _has_speeds(attributes):
            return None
        active = state["state"] == "on"
        value = _number(attributes.get("percentage")) if active else 0
        if value is None:
            return None
        default = _number(attributes.get("percentage_step")) or default
    elif domain == "light":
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


def _color_temperature(domain: str, state: dict, step: float | None) -> Level | None:
    """A lamp that is off or showing a colour reports no temperature: none is made up."""
    attributes = state.get("attributes", {})
    value = _number(attributes.get("color_temp_kelvin"))
    if domain != "light" or state["state"] != "on" or value is None or not _tunable(attributes):
        return None
    low = _number(attributes.get("min_color_temp_kelvin")) or _KELVIN_LIMITS[0]
    high = _number(attributes.get("max_color_temp_kelvin")) or _KELVIN_LIMITS[1]
    return Level(domain, round(value), low, high, step or _KELVIN_STEP, True, COLOR_TEMP)


def _number_level(domain: str, state: dict, step: float | None) -> Level | None:
    attributes = state.get("attributes", {})
    low, high = _number(attributes.get("min")), _number(attributes.get("max"))
    try:
        value = float(state["state"])
    except (TypeError, ValueError):
        return None
    if low is None or high is None or not math.isfinite(value):
        return None
    step = step or _number(attributes.get("step")) or _DEFAULT_STEPS[domain]
    unit = str(attributes.get("unit_of_measurement") or "")
    return Level(domain, _tidy(value), low, high, step, True, unit=unit)


def may_have(domain: str, state: dict | None, adjust: str | None = None) -> bool:
    """Whether the entity could show a level at some time, even if it shows none now."""
    if domain not in _DEFAULT_STEPS:
        return False
    attributes = state.get("attributes", {}) if state else {}
    if adjust == COLOR_TEMP:
        return domain == "light" and (not attributes or _tunable(attributes))
    if domain == "fan" and "supported_features" in attributes:
        return _has_speeds(attributes)
    if domain == "light" and attributes.get("supported_color_modes"):
        return _dimmable(attributes)
    return True


def reached(domain: str, state: dict, target: float, adjust: str | None = None) -> bool:
    """Whether Home Assistant's state shows that the requested level took effect."""
    if adjust == COLOR_TEMP:  # lamps count in mireds: kelvin come back rounded
        level = read(domain, state, adjust=adjust)
        return level is not None and abs(level.value - target) <= _KELVIN_STEP / 2
    if domain in ("light", "fan") and not target:
        return state["state"] == "off"
    if domain == "cover" and state["state"] in ("opening", "closing"):
        return True
    level = read(domain, state)
    if level is None or (domain == "light" and not level.active):
        return False
    if domain in NUMBERS:
        return math.isclose(level.value, target, rel_tol=1e-9, abs_tol=1e-6)
    tolerance = {"climate": 0.05, "cover": 2}.get(domain, 1)
    return abs(level.value - target) <= tolerance


def _dimmable(attributes: dict) -> bool:
    modes = attributes.get("supported_color_modes")
    if modes:
        return any(mode not in ("onoff", "unknown") for mode in modes)
    return _number(attributes.get("brightness")) is not None


def _tunable(attributes: dict) -> bool:
    return COLOR_TEMP in (attributes.get("supported_color_modes") or ())


def _has_speeds(attributes: dict) -> bool:
    features = attributes.get("supported_features")
    if isinstance(features, int):
        return bool(features & _FAN_SPEED)
    return _number(attributes.get("percentage")) is not None


def _tidy(value: float) -> float:
    value = round(value, 6)
    return int(value) if value == int(value) else value


def _number(value: object) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
