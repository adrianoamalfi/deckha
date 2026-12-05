"""What the knobs adjust while a key has them: lamps, fans, thermostats and players.

A setting is read from the state of its entity. Its value is a number, or a position in a
list for an effect, a mode or a source; None when the lamp is showing the other of white and
colour, or the entity names none. The track of a player is not a value: a knob skips it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from deckha.bridge import knobs

PARAMETERS = {
    "light": ("brightness", "color_temp", "color", "effect"),
    "fan": ("speed", "preset"),
    "climate": ("temperature", "mode", "fan_mode", "preset"),
    "media_player": ("volume", "track", "source"),
}
NAMES = {
    "brightness": "Brightness",
    "color_temp": "Temperature",
    "color": "Colour",
    "effect": "Effect",
    "speed": "Speed",
    "preset": "Preset",
    "temperature": "Temperature",
    "mode": "Mode",
    "fan_mode": "Fan",
    "volume": "Volume",
    "track": "Track",
    "source": "Source",
}
# lists: where the names are, where the one in use is (None: the state), and how to pick one
_LISTS = {
    "effect": ("effect_list", "effect", "turn_on", "effect"),
    "preset": ("preset_modes", "preset_mode", "set_preset_mode", "preset_mode"),
    "mode": ("hvac_modes", None, "set_hvac_mode", "hvac_mode"),
    "fan_mode": ("fan_modes", "fan_mode", "set_fan_mode", "fan_mode"),
    "source": ("source_list", "source", "select_source", "source"),
}
CHOICES = tuple(_LISTS)  # applied once the knob has come to rest
COLOUR_MODES = frozenset({"hs", "xy", "rgb", "rgbw", "rgbww"})
# supported_features bits
_PRESET_MODE = {"fan": 8, "climate": 16}
_TARGET_TEMPERATURE = 1
_FAN_MODE = 8
_VOLUME = 4
_SKIP = {1: ("media_next_track", 32), -1: ("media_previous_track", 16)}
_SOURCE = 2048
_PLAYER_DECLARES = frozenset({"playing", "paused", "on", "buffering"})
_WHITE_KELVIN = 4000  # where a coloured lamp turns white
_KELVIN_STEP = 100
_HUE_STEP = 10
_HUE_NEAR = 8  # lamps convert colours: what comes back is not quite what was asked
_PALE = 10  # saturation under which a hue cannot be told


@dataclass(frozen=True)
class Number:
    """Brightness, speed, temperature or volume: the level a knob of a page would turn."""

    level: knobs.Level

    @property
    def value(self) -> float:
        return self.level.value

    def turned(self, direction: int, start: float | None) -> float:
        return self.level.turned(direction, start=start)

    def command(self, target: float) -> tuple[str, dict[str, Any]]:
        return self.level.command(target)

    def text(self, value: float) -> str:
        return self.level.text(value)

    def fraction(self, value: float) -> float:
        return self.level.fraction(value)

    def hue(self, value: float) -> None:
        return None

    def reached(self, state: dict, target: float, moved: bool) -> bool:
        return knobs.reached(self.level.domain, state, target)


@dataclass(frozen=True)
class Kelvin:
    value: float | None
    minimum: float
    maximum: float

    def turned(self, direction: int, start: float | None) -> float:
        base = self.value if start is None else start
        wanted = _WHITE_KELVIN if base is None else base + direction * _KELVIN_STEP
        return round(max(self.minimum, min(self.maximum, wanted)))

    def command(self, target: float) -> tuple[str, dict[str, Any]]:
        return "turn_on", {"color_temp_kelvin": target}

    def text(self, value: float) -> str:
        return f"{value:g} K"

    def fraction(self, value: float) -> float:
        span = self.maximum - self.minimum
        return max(0.0, min(1.0, (value - self.minimum) / span)) if span else 0.0

    def hue(self, value: float) -> None:
        return None

    def reached(self, state: dict, target: float, moved: bool) -> bool:
        return knobs.reached("light", state, target, knobs.COLOR_TEMP)


@dataclass(frozen=True)
class Colour:
    """The hue of a lamp, in degrees round the wheel."""

    value: int | None
    saturation: float
    entry: int  # where a white lamp turns coloured

    def turned(self, direction: int, start: float | None) -> int:
        base = self.value if start is None else start
        return self.entry if base is None else (round(base) + direction * _HUE_STEP) % 360

    def command(self, target: float) -> tuple[str, dict[str, Any]]:
        return "turn_on", {"hs_color": [target, self.saturation]}

    def text(self, value: float) -> str:
        return f"{value:g}°"

    def fraction(self, value: float) -> float:
        return value / 360

    def hue(self, value: float) -> float:
        return value

    def reached(self, state: dict, target: float, moved: bool) -> bool:
        found = shown_hue(state)
        if found is None:
            return False
        # A lamp with a narrow gamut may settle well away from what was asked; a report
        # that leaves the hue where it was says nothing.
        near = abs((found - target + 180) % 360 - 180) <= _HUE_NEAR
        return near or (moved and found != self.value)


@dataclass(frozen=True)
class Choice:
    """An effect, a mode, a source: one of the names the entity lists."""

    param: str
    names: tuple[str, ...]
    value: int | None

    def turned(self, direction: int, start: float | None) -> int:
        base = self.value if start is None else start
        if base is None:
            return 0
        return max(0, min(len(self.names) - 1, int(base) + direction))

    def command(self, target: int) -> tuple[str, dict[str, Any]]:
        _, _, service, argument = _LISTS[self.param]
        return service, {argument: self.names[target]}

    def text(self, value: int) -> str:
        return label(self.param, self.names[value])

    def place(self, name: str | None) -> int | None:
        """Where a name is in the list as it stands now: lists of sources come and go."""
        return self.names.index(name) if name in self.names else None

    def fraction(self, value: int) -> None:
        return None

    def hue(self, value: int) -> None:
        return None

    def reached(self, state: dict, target: int, moved: bool) -> bool:
        return _in_use(self.param, state) == self.names[target]


Setting = Number | Kelvin | Colour | Choice


def label(param: str, name: str) -> str:
    """A name from a list, as the window shows it."""
    return name.replace("_", " ") if param == "mode" else name


def offered(domain: str, state: dict | None) -> tuple[str, ...]:
    """The parameters the entity declares; every one of its kind while nothing is known."""
    attributes = state.get("attributes") if state else None
    if not attributes or (domain == "media_player" and state["state"] not in _PLAYER_DECLARES):
        return PARAMETERS.get(domain, ())  # a player at rest may declare almost nothing
    return tuple(p for p in PARAMETERS.get(domain, ()) if _declares(p, domain, attributes))


def shown_hue(state: dict | None) -> int | None:
    """The hue of a lamp that is showing a colour."""
    if not state or state["state"] != "on":
        return None
    attributes = state.get("attributes", {})
    colour = attributes.get("hs_color")
    if attributes.get("color_mode") not in COLOUR_MODES or not _is_pair(colour):
        return None
    return round(colour[0]) % 360


def read(param: str, state: dict | None, last_hue: int | None = None) -> Setting | None:
    """The parameter as it stands, or None if it cannot be read, and so not be changed, now."""
    if state is None or state["state"] in ("unavailable", "unknown"):
        return None
    domain = state["entity_id"].split(".", 1)[0]
    attributes = state.get("attributes", {})
    if param not in PARAMETERS.get(domain, ()) or not _declares(param, domain, attributes):
        return None
    if domain == "media_player" and state["state"] == "off":
        return None
    if param in ("brightness", "speed", "temperature", "volume"):
        level = knobs.read(domain, state)
        return None if level is None else Number(level)
    if domain in ("light", "fan") and state["state"] != "on":
        return None  # what is off says nothing of these: nothing is made up
    if param == "color_temp":
        low = _number(attributes.get("min_color_temp_kelvin")) or 2000
        high = _number(attributes.get("max_color_temp_kelvin")) or 6500
        value = _number(attributes.get("color_temp_kelvin"))
        return Kelvin(None if value is None else round(value), low, high)
    if param == "color":
        hue = shown_hue(state)
        saturation = 100
        if hue is not None and attributes["hs_color"][1] >= _PALE:
            saturation = round(attributes["hs_color"][1])
        return Colour(hue, saturation, last_hue or 0)
    if param not in _LISTS:
        return None
    names = _names(attributes, _LISTS[param][0])
    if not names:
        return None
    current = _in_use(param, state)
    return Choice(param, names, names.index(current) if current in names else None)


def skip(state: dict | None, direction: int) -> str | None:
    """The service that skips a track one way, if the player can do it now."""
    if state is None or state["state"] in ("off", "unavailable", "unknown"):
        return None
    service, bit = _SKIP[1 if direction > 0 else -1]
    features = state.get("attributes", {}).get("supported_features")
    return service if not isinstance(features, int) or features & bit else None


def switches_on(state: dict, name: str) -> bool:
    """Whether picking this mode would switch a thermostat on."""
    return state["state"] == "off" and name != "off"


def _in_use(param: str, state: dict) -> object:
    attribute = _LISTS[param][1]
    return state["state"] if attribute is None else state.get("attributes", {}).get(attribute)


def _declares(param: str, domain: str, attributes: dict) -> bool:
    modes = set(attributes.get("supported_color_modes") or ())
    features = attributes.get("supported_features")

    def has(bit: int) -> bool:
        return not isinstance(features, int) or bool(features & bit)

    if param == "brightness":
        return knobs.may_have("light", {"attributes": attributes}) and (
            bool(modes - {"onoff", "unknown"}) or attributes.get("brightness") is not None
        )
    if param == "speed":
        return knobs.may_have("fan", {"attributes": attributes})
    if param == "color_temp":
        return knobs.COLOR_TEMP in modes
    if param == "color":
        return bool(modes & COLOUR_MODES)
    if param == "temperature":
        known = isinstance(features, int) or attributes.get("temperature") is not None
        return known and has(_TARGET_TEMPERATURE)
    if param == "volume":
        known = isinstance(features, int) or attributes.get("volume_level") is not None
        return known and has(_VOLUME)
    if param == "track":
        return has(_SKIP[1][1] | _SKIP[-1][1])
    if param == "preset" and not has(_PRESET_MODE[domain]):
        return False
    if param == "fan_mode" and not has(_FAN_MODE):
        return False
    if param == "source" and not has(_SOURCE):
        return False
    return bool(_names(attributes, _LISTS[param][0]))


def _names(attributes: dict, name: str) -> tuple[str, ...]:
    found = attributes.get(name)
    if not isinstance(found, (list, tuple)):
        return ()
    return tuple(item for item in found if isinstance(item, str) and item)


def _is_pair(value: object) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(_number(item) is not None for item in value)
    )


def _number(value: object) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
