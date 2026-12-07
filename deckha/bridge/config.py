"""Configuration loader — reads keys.yaml and validates bindings."""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from difflib import get_close_matches
from pathlib import Path
from typing import Any

import yaml

from deckha.bridge import params
from deckha.bridge.knobs import COLOR_TEMP
from deckha.bridge.rest import AutoPage, RestSettings
from deckha.bridge.window import MAX_VALUES, STYLES, VIEWS
from deckha.hid.layout import BUTTONS, DIALS, KEY_COLS, LCD_KEYS
from deckha.renderer import icons

logger = logging.getLogger(__name__)

TOKEN_PLACEHOLDER = "YOUR_LONG_LIVED_ACCESS_TOKEN"
_EXPONENT = re.compile(r"[-+]?\d+(\.\d+)?[eE][-+]?\d+")
_ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_SERVICE = re.compile(r"[a-z0-9_]+")
# Other ways to target a service call: they would escape the checks made on "entity".
_OTHER_TARGETS = ("entity_id", "device_id", "area_id", "floor_id", "label_id", "target")

DEFAULT_CONFIG_PATH = Path("/etc/deckha/keys.yaml")

_SETTINGS = (
    "home_assistant", "brightness", "keys", "dials", "buttons", "pages", "window", "values",
    "values_style", "standby", "home_after", "auto_pages", "knob_seconds",
)  # fmt: skip
_CONNECTION = ("url", "token")
_KEY_SETTINGS = (
    "tap", "page", "label", "icon", "style", "adjust", "show_state", "hold", "hide", "order",
    "knobs", "activate", "show",
)  # fmt: skip
_BUTTON_SETTINGS = ("tap", "page", "label", "hold")
_DIAL_SETTINGS = ("rotate", "press", "label", "icon", "hold")
_SHORT_DIAL = ("entity", "step", "adjust")
_TURN_SETTINGS = (
    "entity",
    "step",
    "adjust",
    "service",
    "param",
)  # the last two are explained apart
_STANDBY_SETTINGS = ("after", "dim", "off_after", "hours", "when")
_WHEN_SETTINGS = ("entity", "state")
_RULE_SETTINGS = ("entity", "state", "page")
_HOURS = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)\s*-\s*([01]?\d|2[0-3]):([0-5]\d)")
_PAGE_SETTINGS = (
    "title", "sub", "icon", "dot", "keys", "dials", "buttons", "window", "values", "values_style",
)  # fmt: skip
_HOME_SETTINGS = ("title", "icon", "dot", "window")  # the rest is at the top of the file
_WINDOW_SETTINGS = ("views", "player", "weather")
_VALUE_SETTINGS = ("entity", "label", "icon", "min", "max")
_PAGE_NAME = re.compile(r"[a-z0-9_-]{1,30}")

HOME = "home"  # the page made of keys, dials and buttons at the top of the file
# What touching a key that has knobs does: the first is the usual one.
ACTIVATE = ("first", "every", "turning_on", "only")
KNOB_SECONDS = 10  # without a touch, until the knobs are the page's again
KNOB_TIMES = (3, 600)
MOVES = ("next", "previous", "back")  # what a page: setting can say besides a page's name
PARTS = ("state", "icon", "label")  # of a key, from the top as usually drawn


class _ConfigLoader(yaml.SafeLoader):
    """SafeLoader that keeps a row_col key address such as 1_0 as text, not the number 10."""

    def resolve(self, kind, value, implicit):
        if kind is yaml.ScalarNode and implicit[0] and re.fullmatch(r"\d+_\d+", value):
            return "tag:yaml.org,2002:str"
        return super().resolve(kind, value, implicit)

    def __init__(self, stream):
        super().__init__(stream)
        self._checked: set[yaml.Node] = set()

    def flatten_mapping(self, node):
        # Looked at once, as written: flattening adds the merged keys to the node.
        if node not in self._checked:
            self._checked.add(node)
            seen = set()
            for key, _ in node.value:
                if not isinstance(key, yaml.ScalarNode) or key.value == "<<":
                    continue
                if key.value in seen:
                    line = key.start_mark.line + 1
                    raise _DuplicateSetting(f"line {line}: '{_shown(key.value)}' is written twice")
                seen.add(key.value)
        super().flatten_mapping(node)


class _DuplicateSetting(ValueError):
    pass


def _shown(name: object) -> str:
    """A setting's name as it may appear in a message: never something as long as a token."""
    text = str(name)
    return text if len(text) <= 30 else f"{text[:8]}…"


def _group(where: str, data: object) -> dict:
    """A section of settings; empty if left blank. Never echoes what was found instead."""
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{where} must be a group of settings, not a {type(data).__name__}")
    return data


def _check_names(where: str, data: dict, known: tuple[str, ...]) -> None:
    for name in data:
        if name not in known:
            close = get_close_matches(str(name), known, 1)
            advice = f"did you mean {close[0]}?" if close else f"use {', '.join(known)}"
            place = f"{where}.{_shown(name)}" if where else _shown(name)
            raise ValueError(f"{place} is not a known setting: {advice}")


def _standby(data: object) -> RestSettings | None:
    if data is None:
        return None
    data = _group("standby", data)
    _check_names("standby", data, _STANDBY_SETTINGS)
    after = _seconds("standby.after", data.get("after"))
    off_after = _seconds("standby.off_after", data.get("off_after"))
    dim = data.get("dim", 20)
    if type(dim) is not int or not 0 <= dim <= 100:
        raise ValueError(f"standby.dim: expected a whole number from 0 to 100, found {dim!r}")
    hours = _hours(data.get("hours"))
    entity, state = None, "on"
    if data.get("when") is not None:
        when = _group("standby.when", data["when"])
        _check_names("standby.when", when, _WHEN_SETTINGS)
        entity = _entity("standby.when.entity", when.get("entity"))
        state = _state_word("standby.when.state", when.get("state", "on"))
    if after is None and hours is None and entity is None:
        raise ValueError("standby: give after, hours or when")
    return RestSettings(after, dim, off_after, hours, entity, state)


def _rules(data: object, config: BridgeConfig) -> list[AutoPage]:
    if data is None:
        return []
    if not isinstance(data, list):
        raise ValueError("auto_pages must be a list of rules")
    found = []
    for number, item in enumerate(data, 1):
        where = f"auto_pages, rule {number}"
        item = _group(where, item)
        _check_names(where, item, _RULE_SETTINGS)
        entity = _entity(f"{where}.entity", item.get("entity"))
        state = _state_word(f"{where}.state", item.get("state", "on"))
        page = item.get("page")
        if not (isinstance(page, str) and (page == HOME or page in config.pages)):
            raise ValueError(f"{where}.page: name one of the pages")
        found.append(AutoPage(entity, state, page))
    return found


def _seconds(where: str, minutes: object) -> float | None:
    """A time written in minutes."""
    if minutes is None:
        return None
    if not (_is_finite_number(minutes) and minutes > 0):
        raise ValueError(f"{where}: expected a number of minutes above 0")
    return minutes * 60


def _knob_seconds(value: object) -> float:
    low, high = KNOB_TIMES
    if value is None:
        return KNOB_SECONDS
    if not (_is_finite_number(value) and low <= value <= high):
        raise ValueError(f"knob_seconds: expected a number of seconds from {low} to {high}")
    return value


def _hours(value: object) -> tuple[int, int] | None:
    if value is None:
        return None
    found = _HOURS.fullmatch(value.strip()) if isinstance(value, str) else None
    if found:
        start = int(found[1]) * 60 + int(found[2])
        end = int(found[3]) * 60 + int(found[4])
        if start != end:
            return start, end
    raise ValueError('standby.hours: write them as "23:00-07:00"')


def _entity(where: str, entity: object) -> str:
    if not (isinstance(entity, str) and _ENTITY_ID.fullmatch(entity)):
        raise ValueError(f"{where}: expected an entity id such as binary_sensor.door")
    return entity


def _state_word(where: str, state: object) -> str:
    if isinstance(state, bool):
        return "on" if state else "off"  # YAML 1.1 reads on and off as true and false
    if isinstance(state, (str, int, float)) and str(state).strip():
        return str(state).strip()
    raise ValueError(f"{where}: expected the state as text")


def wrong_limit(low: object, high: object) -> str | None:
    """What is wrong with a minimum and a maximum: "min", "max", "order", or None."""
    for name, limit in (("min", low), ("max", high)):
        if limit is not None and not _is_finite_number(limit):
            return name
    if low is not None and high is not None and high <= low:
        return "order"
    return None


def _is_finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an integer too large to be a measure of anything
        return False


def _with_exponent(value: object) -> object:
    """5e-05, as the editor writes small numbers, is text to YAML 1.1."""
    if isinstance(value, str) and _EXPONENT.fullmatch(value):
        return float(value)
    return value


@dataclass
class KeyBinding:
    tap: dict[str, Any] | None = None
    rotate: dict[str, Any] | None = None
    press: dict[str, Any] | None = None
    icon: str | None = None
    label: str | None = None
    show: str | None = None  # the entity this key shows, when it is not the one it acts on
    show_state: bool | None = None  # None: decided by the entity's domain
    style: str | None = None  # "gauge": the key shows the entity's level
    adjust: str | None = None  # "color_temp": the instrument key of a lamp shows that
    hold: bool = False  # tap and press act only when held down
    page: str | None = None  # pressing shows another page instead: a move or a name
    hide: tuple[str, ...] = ()  # parts of the key not shown
    order: tuple[str, ...] = ()  # parts from the top; empty: the usual order
    knobs: dict[int, str] = field(default_factory=dict)  # what each knob turns once touched
    activate: str | None = None  # what a touch of such a key does, one of ACTIVATE


@dataclass
class Page:
    """A further page of the deck. Its knobs and buttons replace the common ones."""

    title: str | None = None
    sub: bool = False  # opened by a key and left with Back: not in the next/previous round
    keys: dict[int, KeyBinding] = field(default_factory=dict)
    dials: dict[int, KeyBinding] = field(default_factory=dict)
    buttons: dict[int, KeyBinding] = field(default_factory=dict)
    window: str | None = None  # the view the wide window shows on arriving here
    values: list[WindowValue] | None = None  # None: those of the first page
    values_style: str | None = None  # None: that of the first page
    icon: str | None = None  # of the keys that open it
    dot: tuple[str, ...] | None = None  # what lights their dot; None: automatic, empty: nothing


@dataclass
class Window:
    """How the wide window is used."""

    views: tuple[str, ...] = VIEWS  # in the order pressing goes round
    player: str | None = None  # whose track the "playing" view shows
    weather: str | None = None  # whose conditions the "weather" view shows


@dataclass
class WindowValue:
    entity: str
    label: str | None = None
    icon: str | None = None
    low: float | None = None  # min: and max: in the file; None: the usual ones, if any
    high: float | None = None


# The first key of every sub-page.
BACK_KEY = KeyBinding(page="back", label="Back", icon="mdi:arrow-left")


@dataclass
class BridgeConfig:
    ha_url: str = ""
    ha_token: str = ""
    brightness: int | None = None
    keys: dict[int, KeyBinding] = field(default_factory=dict)
    dials: dict[int, KeyBinding] = field(default_factory=dict)
    buttons: dict[int, KeyBinding] = field(default_factory=dict)
    pages: dict[str, Page] = field(default_factory=dict)  # all but the first one
    home_title: str | None = None
    window: Window | None = None
    values: list[WindowValue] = field(default_factory=list)  # of the first page
    home_window: str | None = None
    values_style: str | None = None  # of the first page
    home_icon: str | None = None
    home_dot: tuple[str, ...] | None = None
    directory: Path | None = None  # icon files are relative to the config file
    standby: RestSettings | None = None
    home_after: float | None = None  # seconds without a touch before the first page is back
    auto_pages: list[AutoPage] = field(default_factory=list)  # the first that holds wins
    knob_seconds: float = KNOB_SECONDS

    # --- pages ---

    def cycle(self) -> list[str]:
        """The pages that next and previous go round, in the order of the file."""
        return [HOME, *(name for name, page in self.pages.items() if not page.sub)]

    def is_sub(self, name: str) -> bool:
        return name in self.pages and self.pages[name].sub

    def title(self, name: str) -> str:
        if name == HOME:
            return self.home_title or "Home"
        return self.pages[name].title or name

    def icon_on(self, name: str) -> str | None:
        return self.home_icon if name == HOME else self.pages[name].icon

    def dot_on(self, name: str) -> tuple[str, ...] | None:
        return self.home_dot if name == HOME else self.pages[name].dot

    def keys_on(self, name: str) -> dict[int, KeyBinding]:
        if name == HOME:
            return self.keys
        page = self.pages[name]
        return {0: BACK_KEY, **page.keys} if page.sub else page.keys

    def dials_on(self, name: str) -> dict[int, KeyBinding]:
        return self.dials if name == HOME else {**self.dials, **self.pages[name].dials}

    def buttons_on(self, name: str) -> dict[int, KeyBinding]:
        return self.buttons if name == HOME else {**self.buttons, **self.pages[name].buttons}

    def scope(self, section: str, name: str, index: int) -> str:
        """The page whose own setting a control follows: this one, or the first."""
        if name != HOME and (section == "keys" or index in getattr(self.pages[name], section)):
            return name
        return HOME

    # --- the wide window ---

    def window_settings(self) -> Window | None:
        """None: the file says nothing about the wide window, which stays a clock."""
        if self.window is not None:
            return self.window
        pages = self.pages.values()
        used = self.values or self.home_window or self.values_style
        used = used or any(p.window or p.values or p.values_style for p in pages)
        return Window() if used else None

    def values_on(self, name: str) -> list[WindowValue]:
        own = None if name == HOME else self.pages[name].values
        return self.values if own is None else own

    def style_on(self, name: str) -> str:
        own = None if name == HOME else self.pages[name].values_style
        return own or self.values_style or STYLES[0]

    def window_on(self, name: str) -> str | None:
        return self.home_window if name == HOME else self.pages[name].window

    @classmethod
    def load(cls, path: Path | str | None = None, announce: bool = True) -> BridgeConfig:
        path = Path(path) if path else DEFAULT_CONFIG_PATH
        if not path.exists():
            raise FileNotFoundError(f"Config not found: {path}")

        raw = _read_yaml(path)
        if raw is None:
            raise ValueError(f"Config file is empty: {path}")
        if not isinstance(raw, dict):
            raise ValueError(f"Config file must contain settings, not a {type(raw).__name__}")

        try:
            config = cls._build(raw, path.parent)
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from None

        if announce:
            logger.info(
                "Config loaded: %d keys, %d dials from %s",
                len(config.keys),
                len(config.dials),
                path,
            )
        return config

    @classmethod
    def _build(cls, raw: dict, directory: Path) -> BridgeConfig:
        _check_names("", raw, _SETTINGS)
        ha = _group("home_assistant", raw.get("home_assistant"))
        _check_names("home_assistant", ha, _CONNECTION)
        brightness = raw.get("brightness")
        if brightness is not None and not (
            isinstance(brightness, (int, float))
            and not isinstance(brightness, bool)
            and 0 <= brightness <= 100
        ):
            raise ValueError(f"brightness: expected a number from 0 to 100, found {brightness!r}")
        config = cls(
            ha_url=ha.get("url") or "",
            ha_token=ha.get("token") or "",
            brightness=brightness,
            directory=directory,
        )

        cls._read_controls("", raw, config)
        if "window" in raw:
            config.window = cls._parse_window(raw["window"])
        config.values = cls._parse_values("values", raw.get("values"))
        config.values_style = cls._parse_style("values_style", raw.get("values_style"))
        for name, data in _group("pages", raw.get("pages")).items():
            where = f"pages.{_shown(name)}"
            if not isinstance(name, str) or not _PAGE_NAME.fullmatch(name):
                raise ValueError(f"{where}: name a page with lowercase letters, digits, - or _")
            if name in MOVES:
                raise ValueError(f"{where}: this name is reserved, choose another")
            data = _group(where, data)
            _check_names(where, data, _PAGE_SETTINGS)
            title, sub = data.get("title"), data.get("sub", False)
            if title is not None and not isinstance(title, str):
                raise ValueError(f'{where}.title: expected text, found {title!r} (try "{title}")')
            if not isinstance(sub, bool):
                raise ValueError(f"{where}.sub: expected true or false, found {sub!r}")
            window = cls._parse_view(f"{where}.window", data.get("window"))
            icon = cls._parse_page_icon(f"{where}.icon", data.get("icon"))
            dot = cls._parse_dot(f"{where}.dot", data.get("dot"))
            if name == HOME:
                if set(data) - set(_HOME_SETTINGS):
                    raise ValueError(
                        f"{where}: only title, icon, dot and window can be set here; the first "
                        "page's keys, "
                        "dials, buttons and values are at the top of the file"
                    )
                config.home_title, config.home_window = title, window
                config.home_icon, config.home_dot = icon, dot
                continue
            page = Page(title=title, sub=sub, window=window, icon=icon, dot=dot)
            page.values_style = cls._parse_style(f"{where}.values_style", data.get("values_style"))
            if "values" in data:
                page.values = cls._parse_values(f"{where}.values", data["values"])
            cls._read_controls(f"{where}.", data, page)
            if sub and 0 in page.keys:
                raise ValueError(f"{where}.keys: the first key of a sub-page is Back, use another")
            config.pages[name] = page
        config._check_targets()
        config.standby = _standby(raw.get("standby"))
        config.home_after = _seconds("home_after", raw.get("home_after"))
        config.auto_pages = _rules(raw.get("auto_pages"), config)
        config.knob_seconds = _knob_seconds(raw.get("knob_seconds"))
        return config

    @staticmethod
    def _parse_page_icon(where: str, icon: object) -> str | None:
        if icon is not None and not icons.known(icon):
            raise ValueError(f"{where}: expected the mdi:<name> of an existing icon")
        return icon

    @staticmethod
    def _parse_dot(where: str, dot: object) -> tuple[str, ...] | None:
        """true or nothing: automatic; false (or off): never; a list: only those."""
        if dot is None or dot is True:
            return None
        if dot is False:
            return ()
        if not isinstance(dot, list):
            raise ValueError(f"{where}: expected true, false or a list of entity ids")
        if not dot:
            raise ValueError(f"{where}: name at least one entity, or write dot: false")
        found = tuple(_entity(where, entity) for entity in dot)
        if len(set(found)) < len(found):
            raise ValueError(f"{where}: write each entity once")
        return found

    @staticmethod
    def _parse_view(where: str, view: object) -> str | None:
        if view is not None and view not in VIEWS:
            raise ValueError(f"{where}: expected {', '.join(VIEWS)}, found {_shown(view)!r}")
        return view

    @staticmethod
    def _parse_style(where: str, style: object) -> str | None:
        if style is not None and style not in STYLES:
            raise ValueError(f"{where}: expected {', '.join(STYLES)}, found {_shown(style)!r}")
        return style

    @classmethod
    def _parse_window(cls, data: object) -> Window:
        data = _group("window", data)
        _check_names("window", data, _WINDOW_SETTINGS)
        views = data.get("views")
        if views is None:
            views = list(VIEWS)
        if not isinstance(views, list) or not views:
            raise ValueError(f"window.views: expected a list such as [{', '.join(VIEWS)}]")
        for view in views:
            if cls._parse_view("window.views", view) is None or views.count(view) > 1:
                raise ValueError("window.views: write each view once")
        player = data.get("player")
        if player is not None and not (
            isinstance(player, str)
            and _ENTITY_ID.fullmatch(player)
            and player.startswith("media_player.")
        ):
            raise ValueError("window.player: expected an id such as media_player.kitchen")
        weather = data.get("weather")
        if weather is not None and not (
            isinstance(weather, str)
            and _ENTITY_ID.fullmatch(weather)
            and weather.startswith("weather.")
        ):
            raise ValueError("window.weather: expected an id such as weather.home")
        return Window(tuple(views), player, weather)

    @staticmethod
    def _parse_values(where: str, data: object) -> list[WindowValue]:
        if data is None:
            return []
        if not isinstance(data, list):
            raise ValueError(f"{where}: expected a list of values, one '- entity: ...' each")
        if len(data) > MAX_VALUES:
            raise ValueError(f"{where}: the window has room for {MAX_VALUES} values")
        found = []
        for number, item in enumerate(data, 1):
            place = f"{where}, value {number}"
            item = _group(place, item)
            _check_names(place, item, _VALUE_SETTINGS)
            entity = item.get("entity")
            if not isinstance(entity, str) or not _ENTITY_ID.fullmatch(entity):
                raise ValueError(f"{place}: expected entity: with an id such as sensor.room")
            label, icon = item.get("label"), item.get("icon")
            if label is not None and not isinstance(label, str):
                raise ValueError(f'{place}.label: expected text, found {label!r} (try "{label}")')
            if icon is not None and not icons.known(icon):
                raise ValueError(f"{place}.icon: expected the mdi:<name> of an existing icon")
            low, high = _with_exponent(item.get("min")), _with_exponent(item.get("max"))
            if wrong := wrong_limit(low, high):
                if wrong == "order":
                    raise ValueError(f"{place}: max must be greater than min")
                raise ValueError(f"{place}.{wrong}: expected a number")
            found.append(WindowValue(entity, label, icon, low, high))
        return found

    @classmethod
    def _read_controls(cls, prefix: str, raw: dict, into: BridgeConfig | Page) -> None:
        for section, count, parse in (
            ("keys", LCD_KEYS, cls._parse_key),
            ("dials", DIALS, cls._parse_dial),
            ("buttons", BUTTONS, cls._parse_button),
        ):
            kind = section[:-1]
            target = getattr(into, section)
            written_as: dict[int, object] = {}
            for written, data in _group(prefix + section, raw.get(section)).items():
                try:
                    if section != "keys" and not str(written).isdigit():
                        raise ValueError
                    index = cls._parse_key_index(written)
                except ValueError:
                    index = -1
                cls._check(kind, written, index, count)
                if index in written_as:
                    raise ValueError(
                        f"{prefix}{section}.{written} and {prefix}{section}.{written_as[index]} "
                        f"are the same {kind}: it is written twice"
                    )
                written_as[index] = written
                target[index] = parse(f"{prefix}{section}.{written}", data)

    def _check_targets(self) -> None:
        known = {HOME, *MOVES, *self.pages}
        places = [("", self), *((f"pages.{name}.", page) for name, page in self.pages.items())]
        for prefix, place in places:
            for section in ("keys", "buttons"):
                for index, binding in getattr(place, section).items():
                    if binding.page is not None and binding.page not in known:
                        raise ValueError(
                            f"{prefix}{section}.{index}.page: there is no page named "
                            f"{_shown(binding.page)!r}"
                        )

    def require_connection(self) -> None:
        """Check what is needed to talk to Home Assistant. Never echoes the token."""
        if not str(self.ha_url).startswith(("http://", "https://")):
            raise ValueError("home_assistant.url is missing: use http://<host>:8123")
        token = str(self.ha_token)
        if not token or token == TOKEN_PLACEHOLDER:
            raise ValueError("home_assistant.token is missing: paste a long-lived access token")
        if not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError("home_assistant.token contains spaces or invalid characters")

    @staticmethod
    def _parse_key_index(key_id: str | int) -> int:
        s = str(key_id)
        if "_" in s:
            row, col = s.split("_", 1)
            return int(row) * KEY_COLS + int(col)
        return int(s)

    @staticmethod
    def _check(kind: str, written: str | int, index: int, count: int) -> int:
        if not 0 <= index < count:
            raise ValueError(f"{kind} {written!r} does not exist: use 0 to {count - 1}")
        return index

    @classmethod
    def _parse_key(cls, where: str, data: dict | None) -> KeyBinding:
        data = _group(where, data)
        _check_names(where, data, _KEY_SETTINGS)
        return cls._parse_binding(where, data, gauge=True)

    @classmethod
    def _parse_button(cls, where: str, data: dict | None) -> KeyBinding:
        data = _group(where, data)
        _check_names(where, data, _BUTTON_SETTINGS)
        return cls._parse_binding(where, data)

    @classmethod
    def _parse_dial(cls, where: str, data: dict | None) -> KeyBinding:
        data = _group(where, data)
        short = "entity" in data
        _check_names(where, data, _DIAL_SETTINGS + (_SHORT_DIAL if short else ()))
        if short and "rotate" in data:
            raise ValueError(f"{where}: use either entity or rotate, not both")
        if short:
            # Short form: one entity, adjusted by turning and toggled by pressing.
            turn = {key: data[key] for key in _SHORT_DIAL if key in data}
            data = data | {"rotate": turn, "press": data.get("press") or {"entity": data["entity"]}}
        binding = cls._parse_binding(where, data)
        if binding.rotate:
            for name in ("service", "param"):
                if name in binding.rotate:
                    raise ValueError(
                        f"{where}.rotate.{name} is not supported: "
                        "what a knob adjusts follows the entity's type"
                    )
            cls._check_adjust(where, binding.rotate.get("adjust"), binding.rotate["entity"])
            step = binding.rotate.get("step")
            if step is not None and not (isinstance(step, (int, float)) and step > 0):
                raise ValueError(f"{where}.step: expected a positive number, found {step!r}")
        return binding

    @staticmethod
    def _parse_binding(where: str, data: dict, gauge: bool = False) -> KeyBinding:
        page = data.get("page")
        if page is not None:
            if not isinstance(page, str):
                raise ValueError(f"{where}.page: expected next, previous, back or a page's name")
            if data.get("tap") is not None:
                raise ValueError(f"{where}: use either tap or page, not both")
        for name in ("tap", "rotate", "press"):
            action = data.get(name)
            if action is None:
                continue
            entity = action.get("entity") if isinstance(action, dict) else None
            if not isinstance(entity, str) or not _ENTITY_ID.fullmatch(entity):
                raise ValueError(
                    f"{where}.{name}.entity: expected an id such as light.desk, found {entity!r}"
                )
            if "hold" in action:
                raise ValueError(f"{where}.{name}.hold: write hold: true next to {name}, not in it")
            service = action.get("service")
            if service is not None and not (
                isinstance(service, str) and _SERVICE.fullmatch(service)
            ):
                raise ValueError(
                    f"{where}.{name}.service: expected a name such as turn_on, found {service!r}"
                )
            if other := next((key for key in _OTHER_TARGETS if key in action), None):
                raise ValueError(f"{where}.{name}.{other} is not allowed: use only entity")
            if name == "rotate":
                _check_names(f"{where}.rotate", action, _TURN_SETTINGS)
            # Other names are data for the service, but a misspelt "service" is not.
            for key in action:
                if key not in ("entity", "service") and (
                    close := get_close_matches(str(key), ("entity", "service"), 1, 0.8)
                ):
                    raise ValueError(f"{where}.{name}.{_shown(key)}: did you mean {close[0]}?")
        icon = data.get("icon")
        if icon is not None and not isinstance(icon, str):
            raise ValueError(f"{where}.icon: expected mdi:<name> or an image file, found {icon!r}")
        if icon and icon.startswith(icons.PREFIX) and not icons.known(icon):
            raise ValueError(f"{where}.icon: there is no Material Design icon named {icon!r}")
        label = data.get("label")
        if label is not None and not isinstance(label, str):
            raise ValueError(f'{where}.label: expected text, found {label!r} (try "{label}")')
        show_state = data.get("show_state")
        if show_state is not None and not isinstance(show_state, bool):
            raise ValueError(f"{where}.show_state: expected true or false, found {show_state!r}")
        shown = data.get("show")
        if shown is not None:
            if not gauge:
                raise ValueError(f"{where}.show: only a key can show another entity")
            if not isinstance(shown, str) or not _ENTITY_ID.fullmatch(shown):
                raise ValueError(
                    f"{where}.show: expected an id such as sensor.hall, found {shown!r}"
                )
            if page is not None:
                raise ValueError(f"{where}: use either show or page, not both")
        style = data.get("style")
        if style is not None:
            if style != "gauge" or not gauge or not data.get("tap"):
                raise ValueError(f"{where}.style: only gauge is known, on a key with a tap entity")
        adjust = data.get("adjust") if gauge else None
        if adjust is not None:
            if style != "gauge":
                raise ValueError(f"{where}.adjust: only for a key with style: gauge")
            BridgeConfig._check_adjust(where, adjust, data["tap"]["entity"])
        hold = data.get("hold", False)
        if not isinstance(hold, bool):
            raise ValueError(f"{where}.hold: expected true or false, found {hold!r}")
        if hold and not (data.get("tap") or data.get("press")):
            raise ValueError(f"{where}.hold: there is no press to hold, add tap or press")
        hide, order = BridgeConfig._parse_parts(where, data)
        turned, activate = BridgeConfig._parse_knobs(where, data)
        return KeyBinding(
            knobs=turned,
            activate=activate,
            hide=hide,
            order=order,
            page=page,
            hold=hold,
            style=style,
            adjust=adjust,
            tap=data.get("tap"),
            rotate=data.get("rotate"),
            press=data.get("press"),
            icon=data.get("icon"),
            label=data.get("label"),
            show_state=data.get("show_state"),
            show=shown,
        )

    @staticmethod
    def _parse_knobs(where: str, data: dict) -> tuple[dict[int, str], str | None]:
        """What the knobs turn once the key is touched, and what the touch does."""
        written, activate = data.get("knobs"), data.get("activate")
        if written is None:
            if activate is not None:
                raise ValueError(f"{where}.activate: only for a key with knobs")
            return {}, None
        tap = data.get("tap")
        domain = tap["entity"].split(".", 1)[0] if tap else ""
        if domain not in params.PARAMETERS:
            raise ValueError(
                f"{where}.knobs: only for a key whose tap entity is a light, fan, "
                "climate or media player"
            )
        found: dict[int, str] = {}
        for index, param in _group(f"{where}.knobs", written).items():
            if str(index) not in [str(dial) for dial in range(DIALS)]:
                raise ValueError(f"{where}.knobs.{_shown(index)}: use 0, 1 or 2")
            if param not in params.PARAMETERS[domain]:
                known = ", ".join(params.PARAMETERS[domain])
                raise ValueError(f"{where}.knobs.{index}: a {domain} has {known}")
            if param in found.values() or int(index) in found:
                raise ValueError(f"{where}.knobs: give each knob and each parameter once")
            found[int(index)] = param
        if not found:
            raise ValueError(f"{where}.knobs: name at least one knob, or leave knobs out")
        activate = ACTIVATE[0] if activate is None else activate
        if activate not in ACTIVATE:
            raise ValueError(f"{where}.activate: use one of {', '.join(ACTIVATE)}")
        return found, activate

    @staticmethod
    def _check_adjust(where: str, adjust: object, entity: str) -> None:
        if adjust is None:
            return
        if adjust != COLOR_TEMP or not entity.startswith("light."):
            raise ValueError(f"{where}.adjust: only color_temp is known, and only for a light")

    @staticmethod
    def _parse_parts(where: str, data: dict) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Which parts of a key are hidden, and in what order they are drawn."""
        names = ", ".join(PARTS)
        hide = data.get("hide")
        hide = [] if hide is None else hide
        if not (
            isinstance(hide, list)
            and all(part in PARTS for part in hide)
            and len(set(hide)) == len(hide)
        ):
            raise ValueError(f"{where}.hide: expected a list of {names}, such as [state]")
        if len(hide) == len(PARTS):
            raise ValueError(f"{where}.hide: leave at least one of {names} to be seen")
        order = data.get("order")
        if order is None:
            return tuple(hide), ()
        if not (
            isinstance(order, list)
            and len(order) == len(PARTS)
            and all(part in order for part in PARTS)
        ):
            raise ValueError(f"{where}.order: write each of {names} once, from the top")
        return tuple(hide), () if tuple(order) == PARTS else tuple(order)


def _read_yaml(path: Path) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return yaml.load(f, Loader=_ConfigLoader)
    except _DuplicateSetting as error:
        raise ValueError(f"{path}: {error}") from None
    except yaml.YAMLError as error:
        # The full message quotes the offending line, which may be the token.
        mark = getattr(error, "problem_mark", None)
        where = f", line {mark.line + 1} column {mark.column + 1}" if mark else ""
        raise ValueError(f"Invalid YAML in {path}{where}") from None
