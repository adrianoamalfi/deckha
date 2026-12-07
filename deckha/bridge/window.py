"""What the wide window shows when no knob, code or notice needs it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any, NamedTuple

from deckha.bridge import actions
from deckha.renderer import icons, tokens

CLOCK, PLAYING, VALUES, WEATHER = "clock", "playing", "values", "weather"
VIEWS = (CLOCK, PLAYING, VALUES, WEATHER)
MAX_VALUES = 3
STYLES = ("numbers", "arcs", "bars", "big")  # of the chosen values
_PERCENT = (0.0, 100.0)
_CELSIUS = (0.0, 40.0)
_FAHRENHEIT = (32.0, 104.0)

_ACTIVE = ("playing", "paused", "buffering")  # states of a player with something to show
_OPENINGS = ("door", "window", "opening", "garage_door")
_SHORT_UNITS = {"°C": "°", "°F": "°", "%": "%"}
_CLASS_ICONS = {
    "temperature": "mdi:thermometer",
    "humidity": "mdi:water-percent",
    "power": "mdi:flash",
    "energy": "mdi:lightning-bolt",
    "battery": "mdi:battery",
    "illuminance": "mdi:brightness-5",
    "carbon_dioxide": "mdi:molecule-co2",
    "pressure": "mdi:gauge",
}
_DOMAIN_ICONS = {"sensor": "mdi:gauge", "binary_sensor": "mdi:radiobox-marked"}
_WEATHER_ICONS = {
    "clear-night": "mdi:weather-night",
    "cloudy": "mdi:weather-cloudy",
    "fog": "mdi:weather-fog",
    "hail": "mdi:weather-hail",
    "lightning": "mdi:weather-lightning",
    "lightning-rainy": "mdi:weather-lightning-rainy",
    "partlycloudy": "mdi:weather-partly-cloudy",
    "pouring": "mdi:weather-pouring",
    "rainy": "mdi:weather-rainy",
    "snowy": "mdi:weather-snowy",
    "snowy-rainy": "mdi:weather-snowy-rainy",
    "sunny": "mdi:weather-sunny",
    "windy": "mdi:weather-windy",
    "windy-variant": "mdi:weather-windy-variant",
}


class NowPlaying(NamedTuple):
    title: str
    artist: str = ""
    elapsed: int | None = None  # seconds; None: the player does not say
    duration: int | None = None
    paused: bool = False
    cover: int = 0  # changes with the cover picture; 0: none


class Reading(NamedTuple):
    """One of the chosen values."""

    label: str
    value: str
    icon: str
    status: str = ""  # "", "offline", "starting", "missing" or "unavailable"
    fraction: float | None = None  # where the value stands in its range; None: no range


class Readings(NamedTuple):
    rows: tuple[Reading, ...]
    style: str = STYLES[0]


class NowWeather(NamedTuple):
    """The weather entity the "weather" view shows."""

    temperature: str  # "21°"; empty when the entity gives none
    condition: str  # "Partly cloudy"
    icon: str
    details: str = ""  # humidity and wind, when the entity gives them


class PageName(NamedTuple):
    title: str
    position: int | None  # in the round of next and previous; None: a sub-page
    count: int


class Rotation:
    """Which view the window is on.

    Pressing goes round the views. A page may prefer one, shown on arriving there. Music
    that starts takes the window until it stops or the window is pressed.
    """

    def __init__(self) -> None:
        self.chosen: str | None = None  # by pressing; None: the first view
        self._preferred: str | None = None  # by the page
        self._after_music = False  # arrived on the page after the music started
        self._music = False  # the music has the window
        self._active = False  # the player has something to show

    def enter(self, preferred: str | None) -> None:
        self._preferred = preferred
        self._after_music = True

    def follow(self, active: bool) -> None:
        if active and not self._active:
            self._music = True
            self._after_music = False
        elif not active:
            self._music = False
        self._active = active

    def current(self, views: Sequence[str], available: Callable[[str], bool]) -> str:
        preferred = [self._preferred] if self._preferred else []
        music = [PLAYING] if self._music and PLAYING in views else []
        first = preferred + music if self._after_music or not music else music + preferred
        chosen = self.chosen if self.chosen in views else None
        for view in (*first, chosen, *views):
            if view and available(view):
                return view
        return CLOCK

    def press(self, views: Sequence[str], available: Callable[[str], bool]) -> None:
        now = self.current(views, available)
        round_ = [view for view in views if available(view)]
        if not round_:
            return
        after = round_.index(now) + 1 if now in round_ else 0
        self.chosen = round_[after % len(round_)]
        self._preferred = None
        self._music = False


_CONDITIONS = {
    "clear-night": "Clear night",
    "lightning": "Thunderstorm",
    "lightning-rainy": "Thunder and rain",
    "partlycloudy": "Partly cloudy",
    "pouring": "Pouring rain",
    "rainy": "Rain",
    "snowy": "Snow",
    "snowy-rainy": "Sleet",
    "windy-variant": "Windy and cloudy",
}


def has_weather(state: dict | None) -> bool:
    return bool(state) and state["state"] not in ("unavailable", "unknown")


def now_weather(state: dict) -> NowWeather:
    """The weather as the entity reports it now. A forecast needs a service call: not read."""
    attributes = state.get("attributes", {})
    condition = state["state"]
    temperature = _number(attributes.get("temperature"))
    unit = attributes.get("temperature_unit")
    temperature_unit = unit if unit in ("°C", "°F") else "°"
    humidity = _number(attributes.get("humidity"))
    wind = _number(attributes.get("wind_speed"))
    details = []
    if humidity is not None:
        details.append(f"{_rounded(humidity)}%")
    if wind is not None:
        unit = attributes.get("wind_speed_unit")
        details.append(
            f"{_rounded(wind)} {unit}" if isinstance(unit, str) and unit else _rounded(wind)
        )
    return NowWeather(
        f"{_rounded(temperature)}{temperature_unit}" if temperature is not None else "",
        _CONDITIONS.get(condition) or condition.replace("-", " ").replace("_", " ").capitalize(),
        _WEATHER_ICONS.get(condition, "mdi:weather-cloudy"),
        " · ".join(details),
    )


def is_active(state: dict | None) -> bool:
    return bool(state) and state["state"] in _ACTIVE


def now_playing(state: dict, now: datetime | None = None) -> NowPlaying:
    attributes = state.get("attributes", {})
    title = attributes.get("media_title") or attributes.get("friendly_name") or "Playing"
    artist = (
        attributes.get("media_artist")
        or attributes.get("media_series_title")
        or attributes.get("media_album_name")
        or attributes.get("app_name")
        or ""
    )
    paused = state["state"] == "paused"
    duration = _seconds(attributes.get("media_duration"))
    position = _number(attributes.get("media_position"))
    elapsed = None
    if duration and position is not None:
        if not paused and (since := _time(attributes.get("media_position_updated_at"))):
            position += ((now or datetime.now(UTC)) - since).total_seconds()
        elapsed = int(min(max(position, 0), duration))
    else:
        duration = None
    return NowPlaying(str(title), str(artist), elapsed, duration, paused)


def seconds_to_next(state: dict, now: datetime | None = None) -> float:
    """How long until the elapsed time shown for a playing track changes."""
    attributes = state.get("attributes", {})
    position = _number(attributes.get("media_position")) or 0.0
    if since := _time(attributes.get("media_position_updated_at")):
        position += ((now or datetime.now(UTC)) - since).total_seconds()
    return 1.0 - position % 1.0


def reading(
    entity_id: str,
    state: dict | None,
    online: bool,
    starting: bool,
    label: str | None = None,
    icon: str | None = None,
    low: float | None = None,
    high: float | None = None,
) -> Reading:
    domain = actions.domain_of(entity_id)
    attributes: dict[str, Any] = state.get("attributes", {}) if state else {}
    if label is None:
        label = str(attributes.get("friendly_name") or entity_id.split(".", 1)[1])
    kind = attributes.get("device_class")
    weather = _WEATHER_ICONS.get(state["state"]) if state and domain == "weather" else None
    picture = (
        icon
        or icons.known(attributes.get("icon"))
        or weather
        or _CLASS_ICONS.get(kind if isinstance(kind, str) else "")
        or _DOMAIN_ICONS.get(domain)
        or f"mdi:{icons.choose(domain, 'on', None, None)}"
    )
    status = ""
    if not online:
        status = "offline"
    elif state is None:
        status = "starting" if starting else "missing"
    elif state["state"] in ("unavailable", "unknown"):
        status = "unavailable"
    if status:
        return Reading(label, tokens.word(domain, status), picture, status)
    return Reading(
        label,
        _value(domain, state["state"], attributes),
        picture,
        fraction=_fraction(domain, state["state"], attributes, low, high),
    )


def _fraction(
    domain: str, state: str, attributes: dict, low: float | None, high: float | None
) -> float | None:
    """Where a value stands between its limits, or None: no level is made up."""
    unit = attributes.get("unit_of_measurement")
    usual = None
    if domain in ("climate", "weather"):
        number = _number(
            attributes.get("temperature" if domain == "weather" else "current_temperature")
        )
        unit = attributes.get("temperature_unit")
        # A thermostat does not say its unit: no one limits it above 45 degrees Celsius.
        highest = _number(attributes.get("max_temp")) if domain == "climate" else None
        usual = _FAHRENHEIT if unit == "°F" or (highest or 0) > 45 else _CELSIUS
    elif domain == "light":
        brightness = _number(attributes.get("brightness"))
        number = 0.0 if state == "off" else None if brightness is None else brightness / 2.55
        usual = _PERCENT
    else:
        number = _number(state)
        if unit == "%":
            usual = _PERCENT
        elif unit in ("°C", "°F"):
            usual = _CELSIUS if unit == "°C" else _FAHRENHEIT
    low = usual[0] if low is None and usual else low
    high = usual[1] if high is None and usual else high
    if number is None or low is None or high is None or high <= low:
        return None
    return min(max((number - low) / (high - low), 0.0), 1.0)


def _value(domain: str, state: str, attributes: dict) -> str:
    if domain == "weather":
        temperature = _number(attributes.get("temperature"))
        if temperature is not None:
            return f"{_rounded(temperature)}°"
    if domain == "climate":
        temperature = _number(attributes.get("current_temperature"))
        if temperature is not None:
            return f"{_rounded(temperature)}°"
    if domain == "binary_sensor" and attributes.get("device_class") in _OPENINGS:
        return "OPEN" if state == "on" else "CLOSED"
    brightness = _number(attributes.get("brightness"))
    if domain == "light" and state == "on" and brightness is not None:
        return f"{max(1, round(brightness / 255 * 100))}%"
    unit = attributes.get("unit_of_measurement")
    number = _number(state)
    if number is not None:
        text = _rounded(number)
        if not unit:
            return text
        return f"{text}{_SHORT_UNITS[unit]}" if unit in _SHORT_UNITS else f"{text} {unit}"
    if domain in actions.STATEFUL_DOMAINS and state in ("on", "off", "open", "closed"):
        return tokens.word(domain, "on" if actions.is_on(state) else "off")
    return state.replace("_", " ").capitalize()


def _rounded(number: float) -> str:
    return f"{number:.1f}".removesuffix(".0")


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if abs(number) < 1e12 else None  # also rejects inf and nan


def _seconds(value: object) -> int | None:
    number = _number(value)
    return int(number) if number and number > 0 else None


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
