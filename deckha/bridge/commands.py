"""Orders that a Home Assistant automation sends to the deck as a deckha_command event.

They only change what the deck shows: none of them acts on the house.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from deckha.bridge.config import HOME, BridgeConfig
from deckha.hid.layout import LCD_KEYS

EVENT = "deckha_command"
REPLY = "deckha_event"

_TITLE = 60
_MESSAGE = 120
_NAME = 40  # of an id or a page
_LONGEST = 86400.0  # seconds


@dataclass(frozen=True)
class Notify:
    title: str
    message: str = ""
    id: str = ""
    seconds: float = 30.0  # 0: until it is pressed or dismissed
    alert: bool = False
    wake: bool = True


@dataclass(frozen=True)
class Dismiss:
    id: str | None = None  # None: every notice


@dataclass(frozen=True)
class ShowPage:
    page: str
    seconds: float | None = None  # None: it stays; otherwise the deck then goes back
    wake: bool = False


@dataclass(frozen=True)
class Highlight:
    key: int
    page: str = HOME
    seconds: float = 60.0  # 0: until the key is pressed


@dataclass(frozen=True)
class Clear:
    key: int | None = None
    page: str | None = None  # None with no key: every page


@dataclass(frozen=True)
class Wake:
    pass


@dataclass(frozen=True)
class Sleep:
    level: int = 0


Order = Notify | Dismiss | ShowPage | Highlight | Clear | Wake | Sleep

_SETTINGS = {
    "notify": ("title", "message", "id", "seconds", "alert", "wake"),
    "dismiss": ("id",),
    "page": ("page", "seconds", "wake"),
    "highlight": ("key", "page", "seconds"),
    "clear": ("key", "page"),
    "wake": (),
    "rest": ("level",),
}


def parse(data: object) -> Order:
    """The order in an event's data. Raises ValueError saying what is wrong with it."""
    if not isinstance(data, dict):
        raise ValueError("event_data must say which command, for example command: wake")
    command = data.get("command")
    if not isinstance(command, str) or command not in _SETTINGS:
        raise ValueError(f"command: use one of {', '.join(_SETTINGS)}")
    for name in data:
        if name != "command" and name not in _SETTINGS[command]:
            known = ", ".join(_SETTINGS[command]) or "nothing else"
            raise ValueError(f"{command}: {str(name)[:30]!r} is not known, use {known}")

    if command == "notify":
        title = _text(data, "title", _TITLE)
        if not title:
            raise ValueError("notify: give a title")
        return Notify(
            title,
            _text(data, "message", _MESSAGE),
            _text(data, "id", _NAME),
            _seconds(data, 30.0, zero=True),
            _flag(data, "alert", False),
            _flag(data, "wake", True),
        )
    if command == "dismiss":
        return Dismiss(_text(data, "id", _NAME) or None)
    if command == "page":
        page = _text(data, "page", _NAME)
        if not page:
            raise ValueError("page: name the page")
        seconds = None if data.get("seconds") is None else _seconds(data, 0, zero=False)
        return ShowPage(page, seconds, _flag(data, "wake", False))
    if command == "highlight":
        return Highlight(
            _key(data.get("key")),
            _text(data, "page", _NAME) or HOME,
            _seconds(data, 60.0, zero=True),
        )
    if command == "clear":
        key = None if data.get("key") is None else _key(data["key"])
        page = _text(data, "page", _NAME) or (None if key is None else HOME)
        return Clear(key, page)
    if command == "rest":
        level = data.get("level", 0)
        if type(level) is not int or not 0 <= level <= 100:
            raise ValueError("level: use a whole number from 0 to 100")
        return Sleep(level)
    return Wake()


def _text(data: dict, name: str, limit: int) -> str:
    value = data.get(name)
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"{name}: write it as text")
    return " ".join(str(value)[: limit * 2].split())[:limit]


def _flag(data: dict, name: str, usual: bool) -> bool:
    value = data.get(name, usual)
    if not isinstance(value, bool):
        raise ValueError(f"{name}: use true or false")
    return value


def _seconds(data: dict, usual: float, zero: bool) -> float:
    value = data.get("seconds", usual)
    if (
        type(value) not in (int, float)
        or not (0 <= value <= _LONGEST and math.isfinite(value))
        or (value == 0 and not zero)
    ):
        least = "from 0" if zero else "above 0"
        raise ValueError(f"seconds: use a number {least}, a day at most")
    return float(value)


def _key(written: object) -> int:
    if type(written) in (int, str):
        try:
            index = BridgeConfig._parse_key_index(written)
        except ValueError:
            index = -1
        if 0 <= index < LCD_KEYS:
            return index
    raise ValueError('key: name it as in keys.yaml, for example "1_0"')
