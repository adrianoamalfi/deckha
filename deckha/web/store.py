"""Changes to keys.yaml made by the web editor.

The file belongs to the user: comments and layout are kept, the result is checked with the
same rules as at start-up, and anything beyond the edited key must stay as it was.
"""

from __future__ import annotations

import functools
import hashlib
import io
import os
import re
import stat
import tempfile
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import NamedTuple

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.resolver import VersionedResolver
from ruamel.yaml.scalarstring import DoubleQuotedScalarString as Quoted
from ruamel.yaml.tag import Tag

from deckha.bridge.config import (
    _ENTITY_ID,
    _HOURS,
    ACTIVATE,
    HOME,
    KNOB_SECONDS,
    KNOB_TIMES,
    MOVES,
    PARTS,
    BridgeConfig,
    KeyBinding,
    _ConfigLoader,
    wrong_limit,
)
from deckha.bridge.window import MAX_VALUES, STYLES, VIEWS
from deckha.hid.layout import BUTTONS, DIALS, KEY_COLS, LCD_KEYS
from deckha.renderer import icons
from deckha.web import backup

_LABEL_LIMIT = 100
_COUNTS = {"keys": LCD_KEYS, "dials": DIALS, "buttons": BUTTONS}
_PRESSES = ("same", "other", "none")
_MINUTES = (0.01, 7 * 24 * 60)  # shorter than that would be written as 5e-05: text to YAML 1.1
_BY_HAND = "This change would alter other parts of keys.yaml: edit it by hand instead"
_ONE_LINE = "{} written on one line in keys.yaml: edit by hand"


class StaleConfig(ValueError):
    """The file is no longer the one the editor was showing."""


@dataclass
class KeyForm:
    """What the editor can set on a key. Empty text removes a setting."""

    entity: str
    label: str = ""
    icon: str | None = None  # None: leave it as it is
    style: str = ""
    hold: bool = False
    service: str | None = None  # None: leave it as it is; empty: the entity type's usual one
    page: str = ""  # instead of an entity: show another page
    hide: list[str] | None = None  # None: leave them as they are
    order: list[str] | None = None  # None: leave it as it is
    adjust: str | None = None  # None: leave it as it is; empty: the usual of the type
    knobs: dict | None = None  # what each knob turns after a touch; None: leave; empty: none
    activate: str | None = None  # what that touch does; None: leave it as it is
    show: str | None = None  # the entity the key shows; None: leave it; empty: the one it acts on

    def check(self) -> None:
        _check_text(self.label, self.icon)
        if self.page and self.show:
            raise ValueError("A key that shows another page shows no entity")
        if self.page and self.entity:
            raise ValueError("Choose either an entity or a page")
        parts = {"hide": self.hide, "order": self.order}
        BridgeConfig._parse_parts("key", {name: v for name, v in parts.items() if v is not None})

    def _parts(self, current: KeyBinding | None) -> dict:
        found = {}
        for name in ("hide", "order"):
            wanted = getattr(self, name)
            if wanted is None:
                wanted = list(getattr(current, name)) if current else []
            if wanted:
                found[name] = wanted
        return found

    def preview(self, current: KeyBinding | None) -> dict:
        """The key as it would be written, for drawing it without writing anything."""
        icon = self.icon if self.icon is not None else current.icon if current else None
        if self.page:
            face = {"page": self.page, "label": self.label or None, "icon": icon or None}
            return face | self._parts(current)
        before = (current.tap if current else None) or {}
        if not self.entity:  # it only shows something: there is nothing to press
            face = {"show": self.show or None, "label": self.label or None, "icon": icon or None}
            return face | self._parts(current)
        same = str(before.get("entity", "")).split(".")[0] == self.entity.split(".")[0]
        tap = {**(before if same else {}), "entity": self.entity}
        if before.get("entity") != self.entity:
            tap.pop("code", None)
        if self.service is not None and tap.get("service") != (self.service or None):
            tap = {"entity": self.entity} | ({"service": self.service} if self.service else {})
        data = {
            "tap": tap,
            "label": self.label or None,
            "icon": icon or None,
            "style": self.style or None,
            "hold": self.hold,
            "show": self.show or None,
        }
        adjust = self.adjust
        if adjust is None and same and current:
            adjust = current.adjust
        if adjust and self.style and self.entity.startswith("light."):
            data["adjust"] = adjust
        if current and current.show_state is not None:
            data["show_state"] = current.show_state
        return data | self._parts(current)

    def apply(self, binding: CommentedMap) -> None:
        if self.page:
            for name in (
                "tap",
                "style",
                "adjust",
                "show_state",
                "hold",
                "knobs",
                "activate",
                "show",
            ):
                binding.pop(name, None)
            if binding.get("page") != self.page:
                binding["page"] = Quoted(self.page)
            _set_text(binding, "label", self.label)
            _set_text(binding, "icon", self.icon)
            self._apply_parts(binding)
            return
        binding.pop("page", None)
        _set_text(binding, "show", self.show)
        if not self.entity:  # a key that only shows
            for name in ("tap", "style", "adjust", "hold", "knobs", "activate"):
                binding.pop(name, None)
            _set_text(binding, "label", self.label)
            _set_text(binding, "icon", self.icon)
            self._apply_parts(binding)
            return
        before = str((binding.get("tap") or {}).get("entity", ""))
        _set_action(binding, "tap", self.entity)
        self._apply_knobs(binding, before.split(".")[0] == self.entity.split(".")[0])
        if self.service is not None:
            _set_service(binding["tap"], self.service)
        _set_text(binding, "label", self.label)
        _set_text(binding, "icon", self.icon)
        if self.style:
            if binding.get("style") != self.style:
                binding["style"] = self.style
        else:
            binding.pop("style", None)
        usable = self.style and self.entity.startswith("light.")
        _set_text(binding, "adjust", self.adjust if usable else "")
        _set_hold(binding, self.hold)
        self._apply_parts(binding)

    def _apply_knobs(self, binding: CommentedMap, same_kind: bool) -> None:
        if not self.knobs:
            # What a knob turns means nothing for another kind of entity.
            if self.knobs is not None or not same_kind:
                binding.pop("knobs", None)
                binding.pop("activate", None)
            return
        wanted = {int(index): param for index, param in self.knobs.items()}
        current = {int(index): param for index, param in (binding.get("knobs") or {}).items()}
        if current != wanted:
            written = CommentedMap(sorted(wanted.items()))
            written.fa.set_flow_style()
            binding["knobs"] = written
        # The usual touch is not written, unless the file already says it.
        if self.activate and (self.activate != ACTIVATE[0] or "activate" in binding):
            if binding.get("activate") != self.activate:
                binding["activate"] = self.activate

    def _apply_parts(self, binding: CommentedMap) -> None:
        if self.hide is not None:
            _set_list(binding, "hide", self.hide)
        if self.order is not None:
            _set_list(binding, "order", [] if tuple(self.order) == PARTS else self.order)


def _check_text(label: str, icon: str | None) -> None:
    if len(label) > _LABEL_LIMIT:
        raise ValueError(f"label: use at most {_LABEL_LIMIT} characters")
    # Image files can only be named by hand: the editor must not pick files to read.
    if icon and not icon.startswith(icons.PREFIX):
        raise ValueError("icon: use mdi:<name>")


def _set_entity(action: CommentedMap, entity: str, keep: tuple[str, ...] = ()) -> None:
    before = str(action.get("entity", ""))
    if before == entity:
        return
    action.pop("code", None)  # legacy inline alarm codes belong to the previous panel
    if before.split(".")[0] != entity.split(".")[0]:
        # A service and its data only make sense for the kind of entity they were for.
        for name in [name for name in action if name != "entity" and name not in keep]:
            del action[name]
    action["entity"] = Quoted(entity)


def _set_service(action: CommentedMap, service: str) -> None:
    if action.get("service") == (service or None):
        return
    # The data sent with a service means nothing to another one.
    for name in [name for name in action if name not in ("entity", "service")]:
        del action[name]
    if service:
        action["service"] = service
    else:
        action.pop("service", None)


def _set_action(binding: CommentedMap, name: str, entity: str) -> None:
    if binding.get(name) is None:
        binding[name] = CommentedMap()
    _set_entity(binding[name], entity)


def _set_text(binding: CommentedMap, name: str, value: str | None) -> None:
    """None leaves the setting alone, empty text removes it."""
    if value is None:
        return
    if not value:
        binding.pop(name, None)
    elif binding.get(name) != value:
        binding[name] = Quoted(value)


def _set_list(binding: CommentedMap, name: str, values: list) -> None:
    if not values:
        binding.pop(name, None)
    elif list(binding.get(name) or []) != values:
        written = CommentedSeq(values)
        written.fa.set_flow_style()
        binding[name] = written


def _set_number(target: CommentedMap, name: str, value: float | None) -> None:
    if value is None:
        target.pop(name, None)
    elif target.get(name) != value:
        target[name] = value


def _set_step(target: CommentedMap, step: float | None) -> None:
    if step is None:
        target.pop("step", None)
    elif target.get("step") != step:
        target["step"] = int(step) if float(step).is_integer() else float(step)


def _set_hold(binding: CommentedMap, hold: bool) -> None:
    if hold:
        binding["hold"] = True
    else:
        binding.pop("hold", None)


def _lengthen(binding: CommentedMap) -> None:
    """Turn the short form of a knob into rotate and press, comments included."""
    rotate = CommentedMap()
    pressed = binding.get("press") or CommentedMap(entity=Quoted(str(binding["entity"])))
    for name in ("entity", "step", "adjust"):
        if name in binding:
            if name in binding.ca.items:
                rotate.ca.items[name] = binding.ca.items.pop(name)
            rotate[name] = binding.pop(name)
    binding.pop("press", None)
    binding.insert(0, "rotate", rotate)
    binding.insert(1, "press", pressed)


@dataclass
class DialForm:
    """What the editor can set on a knob: what turning adjusts and what pressing does."""

    turn: str = ""  # empty: turning does nothing
    step: float | None = None  # None: the default of the entity's type
    press: str = "same"  # "same" entity, an "other" one, or "none"
    press_entity: str = ""
    label: str = ""
    icon: str | None = None  # None: leave it as it is
    hold: bool = False
    adjust: str | None = None  # None: leave it as it is; empty: the usual of the type

    def check(self) -> None:
        _check_text(self.label, self.icon)
        if self.press not in _PRESSES:
            raise ValueError("press: choose same, other or none")
        if self.press == "same" and not self.turn:
            raise ValueError("Choose what turning the knob adjusts")
        if self.press == "other" and not self.press_entity:
            raise ValueError("Choose the entity that pressing the knob acts on")
        if self.press == "none" and not self.turn:
            raise ValueError("This knob would do nothing: remove it instead")
        if self.step is not None and not 0 < self.step <= 1000:
            raise ValueError("step: use a positive number")

    def apply(self, binding: CommentedMap) -> None:
        short = "entity" in binding or not ("rotate" in binding or "press" in binding)
        if short and self.turn and self.press != "none":
            _set_entity(binding, self.turn, keep=("step", "label", "icon", "press", "hold"))
            _set_step(binding, self.step)
            _set_text(binding, "adjust", self.adjust)
            if self.press == "same":
                if "press" in binding and binding["press"] != {"entity": self.turn}:
                    del binding["press"]
            else:
                _set_action(binding, "press", self.press_entity)
        else:
            if "entity" in binding:
                _lengthen(binding)
            if self.turn:
                _set_action(binding, "rotate", self.turn)
                _set_step(binding["rotate"], self.step)
                _set_text(binding["rotate"], "adjust", self.adjust)
            else:
                binding.pop("rotate", None)
            if self.press == "none":
                binding.pop("press", None)
            elif self.press == "other":
                _set_action(binding, "press", self.press_entity)
            elif binding.get("press") != {"entity": self.turn}:
                binding["press"] = CommentedMap(entity=Quoted(self.turn))
        _set_text(binding, "label", self.label)
        _set_text(binding, "icon", self.icon)
        _set_hold(binding, self.hold and self.press != "none")


@dataclass
class PageForm:
    """What the editor can set on a page. The first page cannot be a sub-page."""

    title: str = ""
    sub: bool = False
    icon: str | None = None  # None: leave it as it is; empty: the usual one
    dot: bool | list | None = None  # None: leave it; True: automatic; False: never; or a list

    def check(self) -> None:
        _check_text(self.title, self.icon)
        if self.icon:
            BridgeConfig._parse_page_icon("icon", self.icon)
        if self.dot == []:
            raise ValueError("Choose at least one entity, or switch the dot off")
        if self.dot is not None:
            BridgeConfig._parse_dot("dot", self.dot)

    def brings_nothing(self) -> bool:
        """Whether it only says what a page without settings already has."""
        return not (self.title or self.icon) and self.dot in (None, True)

    def leaves_nothing(self, written: set[str]) -> bool:
        """Whether, of these settings, none would remain."""
        cleared = {"title"}  # it brings nothing: an empty title removes the one written
        cleared |= {"icon"} if self.icon == "" else set()
        cleared |= {"dot"} if self.dot is True else set()
        return self.brings_nothing() and written <= cleared

    def apply(self, page: CommentedMap) -> None:
        if not self.title:
            page.pop("title", None)
        elif "title" not in page:
            page.insert(0, "title", Quoted(self.title))
        elif page["title"] != self.title:
            page["title"] = Quoted(self.title)
        if not self.sub:
            page.pop("sub", None)
        elif page.get("sub") is not True:
            if "sub" in page:
                page["sub"] = True
            else:
                page.insert(int("title" in page), "sub", True)
        if self.icon == "":
            page.pop("icon", None)
        elif self.icon is not None and page.get("icon") != self.icon:
            _put_setting(page, "icon", Quoted(self.icon))
        if self.dot is True:
            page.pop("dot", None)
        elif self.dot is False:
            if page.get("dot") is not False:
                _put_setting(page, "dot", False)
        elif self.dot is not None:
            before = page.get("dot")
            if not isinstance(before, list) or list(before) != self.dot:
                written = CommentedSeq(self.dot)
                written.fa.set_flow_style()
                _put_setting(page, "dot", written)


def _put_setting(page: CommentedMap, name: str, value: object) -> None:
    """Change a setting of a page where it is, or add it after those that name the page."""
    if name in page:
        page[name] = value
    else:
        page.insert(sum(other in page for other in ("title", "sub", "icon")), name, value)


@dataclass
class WindowForm:
    """The views pressing the wide window goes round, whose track and whose weather it shows."""

    views: list[str]
    player: str = ""
    weather: str = ""

    def check(self) -> None:
        if not self.views or any(
            view not in VIEWS or self.views.count(view) > 1 for view in self.views
        ):
            raise ValueError("Choose at least one view")
        if self.player and not (
            _ENTITY_ID.fullmatch(self.player) and self.player.startswith("media_player.")
        ):
            raise ValueError("Choose a media player")
        if self.weather and not (
            _ENTITY_ID.fullmatch(self.weather) and self.weather.startswith("weather.")
        ):
            raise ValueError("Choose a weather entity")

    def apply(self, section: CommentedMap) -> None:
        if list(section.get("views") or VIEWS) != self.views or "views" not in section:
            views = CommentedSeq(self.views)
            views.fa.set_flow_style()
            section["views"] = views
        if not self.player:
            section.pop("player", None)
        elif section.get("player") != self.player:
            section["player"] = Quoted(self.player)
        if not self.weather:
            section.pop("weather", None)
        elif section.get("weather") != self.weather:
            section["weather"] = Quoted(self.weather)


@dataclass
class ValuesForm:
    """What the window shows for one page: its values, and the view it prefers."""

    values: list[dict] | None  # None: those of the first page
    window: str = ""  # empty: no preference
    style: str | None = None  # None: leave it; empty: numbers, or that of the first page

    def check(self) -> None:
        if self.window and self.window not in VIEWS:
            raise ValueError("Choose one of the views")
        if self.style and self.style not in STYLES:
            raise ValueError("Choose one of the styles")
        if self.values is None:
            return
        if len(self.values) > MAX_VALUES:
            raise ValueError(f"The window has room for {MAX_VALUES} values")
        for value in self.values:
            if not isinstance(value, dict) or not all(
                isinstance(value.get(name, ""), str) for name in ("entity", "label")
            ):
                raise ValueError("values: missing or of the wrong kind")
            if not _ENTITY_ID.fullmatch(value.get("entity", "")):
                raise ValueError("Choose an entity for every value")
            icon = value.get("icon")
            if not isinstance(icon, (str, type(None))):
                raise ValueError("icon: use mdi:<name>")
            _check_text(value.get("label", ""), icon)
            low, high = value.get("min"), value.get("max")
            if wrong := wrong_limit(low, high):
                if wrong == "order":
                    raise ValueError("The maximum must be greater than the minimum")
                raise ValueError("Minimum and maximum must be numbers")

    def listed(self, old: object) -> CommentedSeq:
        """The list to write; an entry that stays keeps what was written about it."""
        before = list(old) if isinstance(old, list) else []
        written = old if isinstance(old, CommentedSeq) else CommentedSeq()
        found = []
        for value in self.values:
            entry = next((item for item in before if item.get("entity") == value["entity"]), None)
            if entry is None:
                entry = CommentedMap(entity=Quoted(value["entity"]))
            else:
                before.remove(entry)
            _set_text(entry, "label", value.get("label", ""))
            _set_text(entry, "icon", value.get("icon"))
            _set_number(entry, "min", value.get("min"))
            _set_number(entry, "max", value.get("max"))
            found.append(entry)
        if list(written) != found:
            written = CommentedSeq(found)
        return written


@dataclass
class BehaviourForm:
    """When the screen rests, and when the deck changes page on its own. Times are in minutes."""

    standby: dict | None  # as behaviour() gives it; None: the screen never rests
    home_after: float | None
    rules: list[dict]
    knob_seconds: float | None = None  # before a key gives the knobs back; None: as it is

    def checked(self, pages: set[str]) -> BehaviourForm:
        """The same settings, tidied as they will be written; refuses what the daemon would."""
        standby = None if self.standby is None else _checked_standby(self.standby)
        if self.home_after is not None:
            _check_minutes("Back to the first page", self.home_after)
        seconds, (low, high) = self.knob_seconds, KNOB_TIMES
        if seconds is not None and not (type(seconds) in (int, float) and low <= seconds <= high):
            raise ValueError(f"Knobs of a key: use a number of seconds from {low} to {high}")
        if not isinstance(self.rules, list):
            raise ValueError("rules: missing or of the wrong kind")
        rules = []
        for number, rule in enumerate(self.rules, 1):
            where = f"Rule {number}"
            if not isinstance(rule, dict):
                raise ValueError(f"{where} is of the wrong kind")
            entity, state, page = (rule.get(name) for name in ("entity", "state", "page"))
            if not (isinstance(entity, str) and _ENTITY_ID.fullmatch(entity.strip())):
                raise ValueError(f"{where}: choose an entity")
            if not (isinstance(state, str) and state.strip()):
                raise ValueError(f"{where}: write the state to wait for")
            if not (isinstance(page, str) and page in pages):
                raise ValueError(f"{where}: choose one of the pages")
            rules.append({"entity": entity.strip(), "state": state.strip(), "page": page})
        return BehaviourForm(standby, self.home_after, rules, seconds)


def behaviour(config: BridgeConfig) -> dict:
    """Rest and automatic pages as the editor shows them."""
    rest = config.standby
    return {
        "standby": None
        if rest is None
        else {
            "after": _minutes(rest.after),
            "dim": rest.dim,
            "offAfter": _minutes(rest.off_after),
            "hours": "" if rest.hours is None else "-".join(map(_clock, rest.hours)),
            "entity": rest.entity or "",
            "state": rest.state,
        },
        "homeAfter": _minutes(config.home_after),
        "rules": [asdict(rule) for rule in config.auto_pages],
        "knobSeconds": config.knob_seconds,
    }


def _minutes(seconds: float | None) -> float | None:
    if seconds is None:
        return None
    minutes = round(seconds / 60, 6)
    return int(minutes) if minutes == int(minutes) else minutes


def _clock(minute: int) -> str:
    return f"{minute // 60:02}:{minute % 60:02}"


def _check_minutes(where: str, value: object) -> None:
    low, high = _MINUTES
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{where}: use a number of minutes above 0, a week at most")


def _checked_standby(given: object) -> dict:
    if not isinstance(given, dict):
        raise ValueError("standby: missing or of the wrong kind")
    after, off_after = given.get("after"), given.get("offAfter")
    if after is not None:
        _check_minutes("Dim after", after)
    if off_after is not None:
        _check_minutes("Switch off after", off_after)
    dim = given.get("dim")
    if type(dim) is not int or not 0 <= dim <= 100:
        raise ValueError("Brightness while dimmed: use a number from 0 to 100")
    hours, entity, state = (given.get(name, "") for name in ("hours", "entity", "state"))
    if not all(isinstance(text, str) for text in (hours, entity, state)):
        raise ValueError("standby: missing or of the wrong kind")
    hours, entity, state = hours.strip(), entity.strip(), state.strip()
    if hours:
        found = _HOURS.fullmatch(hours)
        if not found:
            raise ValueError("Quiet hours: give both ends, such as 23:00 and 07:00")
        start = int(found[1]) * 60 + int(found[2])
        end = int(found[3]) * 60 + int(found[4])
        if start == end:
            raise ValueError("Quiet hours: the two ends must differ")
        hours = f"{_clock(start)}-{_clock(end)}"
    if entity:
        if not _ENTITY_ID.fullmatch(entity):
            raise ValueError("Quiet while: choose an entity")
        if not state:
            raise ValueError("Quiet while: write the state of the entity")
    if after is None and not hours and not entity:
        raise ValueError("Say when the screen should rest: after a while, at set hours or both")
    return {
        "after": after,
        "dim": dim,
        "offAfter": off_after,
        "hours": hours,
        "entity": entity,
        "state": state if entity else "on",
    }


@dataclass
class _Connection:
    url: str
    token: str

    def apply(self, section: CommentedMap) -> None:
        for name, value in (("url", self.url), ("token", self.token)):
            if section.get(name) != value:
                section[name] = Quoted(value)


@dataclass
class Snapshot:
    config: BridgeConfig
    version: str


class ConfigStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._last: Snapshot | None = None
        # The file as it was before the last change made here, and the version that change left.
        self._before: tuple[bytes, str] | None = None

    def read(self) -> Snapshot:
        """The configuration in the file now; it is parsed again only when the file changes."""
        version = self._version(self._bytes())
        if self._last is None or self._last.version != version:
            self._last = Snapshot(BridgeConfig.load(self.path, announce=False), version)
        return self._last

    def save_key(
        self, index: int, form: KeyForm | None, version: str, page: str = HOME
    ) -> BridgeConfig:
        """Write one key, or empty it with None. Returns the configuration now in the file."""
        return self._save_control("keys", index, form, version, page)

    def save_dial(
        self, index: int, form: DialForm | None, version: str, page: str = HOME
    ) -> BridgeConfig:
        """On a further page, None makes the knob follow the first page again."""
        return self._save_control("dials", index, form, version, page)

    def save_button(
        self, index: int, form: KeyForm | None, version: str, page: str = HOME
    ) -> BridgeConfig:
        return self._save_control("buttons", index, form, version, page)

    def add_page(self, form: PageForm, version: str) -> tuple[BridgeConfig, str]:
        """Add an empty page after the others. Returns also the name it got."""
        form.check()
        if not form.title:
            raise ValueError("Give the page a name")
        name = _page_name(form.title, self.read().config)
        return self._save(version, lambda text: _with_new_page(text, name, form)), name

    def save_page(self, name: str, form: PageForm, version: str) -> BridgeConfig:
        """Change a page's title, kind, icon and dot."""
        form.check()
        if name == HOME and form.sub:
            raise ValueError("The first page cannot be a sub-page")
        config = self._with_page(name)
        untouched = (config.home_title, config.home_icon, config.home_dot) == (None, None, None)
        if name == HOME and untouched and form.brings_nothing():
            return config
        return self._save(version, lambda text: _with_page_settings(text, name, form))

    def save_window(
        self,
        form: WindowForm | None,
        version: str,
        page: str = HOME,
        values: ValuesForm | None = None,
    ) -> BridgeConfig:
        """Write how the window is used, and the values and preferred view of one page."""
        for part in (form, values):
            if part:
                part.check()
        self._with_page(page)

        def change(text: str) -> str:
            if form:
                text = _with_window(text, form)
            if values is None:
                return text
            if page == HOME:
                return _with_home_window(text, values)
            return _with_page_window(text, page, values)

        return self._save(version, change)

    def delete_page(self, name: str, version: str) -> BridgeConfig:
        if name == HOME:
            raise ValueError("The first page cannot be removed")
        if user := _opener(self._with_page(name), name):
            raise ValueError(f"{user} opens this page: change it first")
        if any(rule.page == name for rule in self.read().config.auto_pages):
            raise ValueError("An automatic page rule shows this page: change the rule first")
        return self._save(version, lambda text: _without_page(text, name))

    def _with_page(self, name: str) -> BridgeConfig:
        config = self.read().config
        if name != HOME and name not in config.pages:
            raise ValueError("That page does not exist")
        return config

    def move(
        self, section: str, source: tuple[str, int], target: tuple[str, int], version: str
    ) -> BridgeConfig:
        """Move a control to another place; what is there takes the place it leaves."""
        for place in (source, target):
            self._check_place(section, *place)

        def change(text: str) -> str:
            moving = _control_block(text, section, *source)
            if moving is None:
                raise ValueError("There is nothing to move there")
            if source == target:
                return text
            there = _control_block(text, section, *target)
            text = _put(text, section, *target, moving)
            return _put(text, section, *source, there)

        return self._save(version, change)

    def copy(self, section: str, page: str, index: int) -> Clip:
        """A control as it is now, wherever it is set, ready to be pasted."""
        self._check_place(section, page, index)
        config = self.read().config
        if section != "keys":
            page = config.scope(section, page, index)
        block = _control_block(self._bytes().decode("utf-8"), section, page, index)
        if block is None:
            raise ValueError("There is nothing to copy there")
        return Clip(section, tuple(block), _bindings(config, section, page)[index])

    def paste(self, clip: Clip, page: str, index: int, version: str) -> BridgeConfig:
        self._check_place(clip.section, page, index)
        return self._save(
            version, lambda text: _put(text, clip.section, page, index, list(clip.lines))
        )

    def duplicate_page(self, name: str, version: str) -> tuple[BridgeConfig, str]:
        """Add a copy of a page after it. Returns also the name it got."""
        config = self._with_page(name)
        title = f"{config.title(name)[: _LABEL_LIMIT - 5]} copy"
        new = _page_name(title, config)
        return self._save(version, lambda text: _duplicated(text, name, new, title, config)), new

    def reorder_page(self, name: str, before: str | None, version: str) -> BridgeConfig:
        """Put a page before another one; with None, after all of them."""
        if HOME in (name, before):
            raise ValueError("The first page stays the first")
        self._with_page(name)
        if before is not None:
            self._with_page(before)
        if name == before:
            return self.read().config
        return self._save(version, lambda text: _reordered(text, name, before))

    def _check_place(self, section: str, page: str, index: int) -> None:
        if section not in _COUNTS or not 0 <= index < _COUNTS[section]:
            raise ValueError("That place does not exist")
        config = self._with_page(page)
        if section == "keys" and index == 0 and config.is_sub(page):
            raise ValueError("The first key of a sub-page is Back")

    def save_brightness(self, level: int, version: str) -> BridgeConfig:
        if not 0 <= level <= 100:
            raise ValueError("brightness: use a number from 0 to 100")
        return self._save(version, lambda text: _with_brightness(text, level))

    def save_behaviour(self, form: BehaviourForm, version: str) -> BridgeConfig:
        config = self.read().config
        form = form.checked({HOME, *config.pages})
        return self._save(version, lambda text: _with_behaviour(text, form, behaviour(config)))

    def save_connection(self, url: str, token: str, version: str) -> BridgeConfig:
        BridgeConfig(ha_url=url, ha_token=token).require_connection()
        config = self._save(version, lambda text: _with_connection(text, _Connection(url, token)))
        self._before = None  # an old token is never brought back
        self._backup().unlink(missing_ok=True)  # nor kept: it may have been replaced for cause
        return config

    def export(self) -> str:
        """The setup to keep elsewhere, without the way to Home Assistant."""
        try:
            text = self._bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(f"{self.path.name} is not a text file") from None
        return backup.export(text)

    def inspect(self, chosen: bytes) -> dict:
        """What restoring a chosen file would bring; nothing is changed."""
        merged = backup.merge(chosen, self._bytes())
        try:
            handle, name = tempfile.mkstemp(prefix=".keys-", dir=self.path.parent)
            temporary = Path(name)
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(merged)
                config = self._loaded(temporary)
            finally:
                temporary.unlink(missing_ok=True)
        except OSError as error:
            raise ValueError(f"The file cannot be checked: {error.strerror}") from None
        places = [config, *config.pages.values()]
        bindings = [
            binding
            for place in places
            for section in _COUNTS
            for binding in getattr(place, section).values()
        ]
        pictures = {
            binding.icon
            for binding in bindings
            if binding.icon and not binding.icon.startswith(icons.PREFIX)
        }
        return {
            "pages": len(places),
            "keys": sum(len(place.keys) for place in places),
            "knobs": sum(len(place.dials) for place in places),
            "missing": sorted(
                picture for picture in pictures if not (self.path.parent / picture).is_file()
            ),
        }

    def restore(self, chosen: bytes, version: str) -> BridgeConfig:
        """Replace the setup with a chosen file; the connection of this file stays."""
        current = self._bytes()
        if self._version(current) != version:
            raise StaleConfig("keys.yaml has changed: reload the page and try again")
        return self._replace(current, backup.merge(chosen, current))

    def _loaded(self, temporary: Path) -> BridgeConfig:
        """A candidate file, checked as at start-up; errors speak of keys.yaml."""
        try:
            return BridgeConfig.load(temporary, announce=False)
        except ValueError as error:
            raise ValueError(str(error).replace(str(temporary), self.path.name)) from None

    def undo(self, version: str) -> BridgeConfig:
        """Take back the last change made here, if the file is still as that change left it."""
        current = self._bytes()
        if self._before is None or not self._before[1] == self._version(current) == version:
            raise StaleConfig("There is nothing to undo any more")
        config = self._replace(current, self._before[0])
        self._before = None
        return config

    def _save_control(
        self, section: str, index: int, form: KeyForm | DialForm | None, version: str, page: str
    ) -> BridgeConfig:
        if not 0 <= index < _COUNTS[section]:
            raise ValueError(f"{section[:-1]} {index} does not exist")
        if form:
            form.check()
        if page == HOME:
            return self._save(version, lambda text: _rewritten(text, section, index, form))
        self._with_page(page)
        return self._save(version, lambda text: _in_page(text, page, section, index, form))

    def _save(self, version: str, change: Callable[[str], str]) -> BridgeConfig:
        original = self._bytes()
        if self._version(original) != version:
            raise StaleConfig("keys.yaml has changed: reload the page and try again")
        BridgeConfig.load(self.path, announce=False)  # never build on a file that is already wrong
        text = original.decode("utf-8")
        changed = change(text)
        if changed == text:
            self._before = None  # "Undo" must not reach back to an earlier change
            return BridgeConfig.load(self.path, announce=False)
        return self._replace(original, changed.encode("utf-8"))

    def _replace(self, original: bytes, changed: bytes) -> BridgeConfig:
        mode = stat.S_IMODE(self.path.stat().st_mode)
        try:
            with (
                _staged(self.path.parent, changed, mode) as temporary,
                _staged(self.path.parent, original, mode) as previous,
            ):
                config = self._loaded(temporary)
                if self.path.read_bytes() != original:
                    raise StaleConfig("keys.yaml has changed: reload the page and try again")
                previous.replace(self._backup())
                temporary.replace(self.path)
                self._before = (original, self._version(changed))
        except OSError as error:
            raise ValueError(f"{self.path.name} cannot be written: {error.strerror}") from None
        return config

    def _backup(self) -> Path:
        return self.path.with_name(self.path.name + ".bak")

    def _bytes(self) -> bytes:
        try:
            return self.path.read_bytes()
        except OSError as error:
            raise ValueError(f"{self.path.name} cannot be read: {error.strerror}") from None

    @staticmethod
    def _version(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()[:16]


@contextmanager
def _staged(directory: Path, content: bytes, mode: int) -> Iterator[Path]:
    handle, name = tempfile.mkstemp(prefix=".keys-", dir=directory)
    path = Path(name)
    try:
        # mkstemp restricts access until the write has completed.
        with os.fdopen(handle, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        path.chmod(mode)
        yield path
    finally:
        path.unlink(missing_ok=True)


class _Resolver(VersionedResolver):
    """Like the daemon's loader: a row_col key address is text, not a number."""

    def resolve(self, kind, value, implicit):
        if kind.__name__ == "ScalarNode" and implicit[0] and re.fullmatch(r"\d+_\d+", value):
            return Tag(suffix="tag:yaml.org,2002:str")
        return super().resolve(kind, value, implicit)


def _editor(step: int) -> YAML:
    editor = YAML()
    editor.Resolver = _Resolver
    editor.preserve_quotes = True
    editor.width = 4096
    editor.indent(mapping=step, sequence=step + 2, offset=step)
    return editor


def _split(text: str) -> tuple[list[str], list, str]:
    """The lines of the file, its top-level settings and its line ending."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    root = yaml.compose("\n".join(lines), Loader=_ConfigLoader)
    return lines, root.value if root else [], newline


def _section(lines: list[str], top: list, wanted: str):
    """(first line, line after the last, value node) of a top-level setting, or None."""
    for position, (name, value) in enumerate(top):
        if name.value == wanted:
            end = top[position + 1][0].start_mark.line if position + 1 < len(top) else len(lines)
            return name.start_mark.line, end, value
    return None


def _joined(text: str, lines: list[str], newline: str, forget: Callable[[dict], None]) -> str:
    changed = newline.join(lines) + newline
    _check_untouched(text, changed, forget)
    return changed


def _with_brightness(text: str, level: int) -> str:
    lines, top, newline = _split(text)
    found = _section(lines, top, "brightness")
    if found:
        first = found[0]
        old = re.match(r"^brightness\s*:[ \t]*(?:[^#\s]+)?([ \t]*#.*)?", lines[first])
        comment = (old and old[1]) or ""
        if comment.startswith("#"):  # there was no value: a comment needs a space before it
            comment = f" {comment}"
        lines[first] = f"brightness: {level}{comment}"
    else:
        keys = _section(lines, top, "keys")
        lines.insert(keys[0] if keys else len(lines), f"brightness: {level}")
    return _joined(text, lines, newline, lambda data: data.pop("brightness", None))


def _with_behaviour(text: str, form: BehaviourForm, shown: dict) -> str:
    """Only the settings that differ from those the file holds are written again."""

    def rest(old: object) -> object:
        section = old if isinstance(old, CommentedMap) else CommentedMap()
        _apply_standby(section, form.standby, shown["standby"] or {})
        return section

    def listed(old: object) -> object:
        written = old if isinstance(old, CommentedSeq) else CommentedSeq()
        found = []
        for position, rule in enumerate(form.rules):
            if position < len(shown["rules"]) and shown["rules"][position] == rule:
                found.append(written[position])  # as it was written
            else:
                entry = CommentedMap(
                    entity=Quoted(rule["entity"]), state=Quoted(rule["state"]), page=rule["page"]
                )
                entry.fa.set_flow_style()
                found.append(entry)
        if len(found) != len(written):
            return CommentedSeq(found)
        for position, entry in enumerate(found):
            if written[position] is not entry:
                written[position] = entry
        return written

    for name, key, value, update in (
        ("standby", "standby", form.standby, rest),
        ("home_after", "homeAfter", form.home_after, lambda old: form.home_after),
        ("auto_pages", "rules", form.rules or None, listed),
    ):
        if value == (shown[key] or None):
            continue
        changed = _set_setting(text, name, None if value is None else update, before="pages")
        _check_untouched(text, changed, lambda data, name=name: data.pop(name, None))
        text = changed
    seconds = form.knob_seconds
    if seconds is not None and seconds != shown["knobSeconds"]:
        update = None if seconds == KNOB_SECONDS else lambda old: seconds
        changed = _set_setting(text, "knob_seconds", update, before="pages")
        _check_untouched(text, changed, lambda data: data.pop("knob_seconds", None))
        text = changed
    return text


def _apply_standby(section: CommentedMap, wanted: dict, shown: dict) -> None:
    new = not shown
    for name, key in (("after", "after"), ("off_after", "offAfter")):
        if wanted[key] != shown.get(key):
            _set_number(section, name, wanted[key])
    if new or wanted["dim"] != shown["dim"]:
        section["dim"] = wanted["dim"]
    if wanted["hours"] != shown.get("hours", ""):
        _set_text(section, "hours", wanted["hours"])
    if not wanted["entity"]:
        section.pop("when", None)
    elif (wanted["entity"], wanted["state"]) != (shown.get("entity"), shown.get("state")):
        when = section.get("when")
        if not isinstance(when, CommentedMap):
            when = section["when"] = CommentedMap()
            when.fa.set_flow_style()
        _set_text(when, "entity", wanted["entity"])
        if wanted["state"] != shown.get("state") or "state" not in when:
            when["state"] = Quoted(wanted["state"])


def _with_connection(text: str, connection: _Connection) -> str:
    lines, top, newline = _split(text)
    found = _section(lines, top, "home_assistant")
    if found:
        first, stop, _ = found
        while stop > first + 1 and _belongs_to_what_follows(lines[stop - 1], 0):
            stop -= 1
        lines[first:stop] = _edited(lines[first:stop], 0, connection)
    else:
        lines[0:0] = _edited(["home_assistant:"], 0, connection)
    return _joined(text, lines, newline, lambda data: data.pop("home_assistant", None))


def _rewritten(text: str, section: str, index: int, form: KeyForm | DialForm | None) -> str:
    """The file with one control changed by a form, or emptied with None."""
    if form is None:
        return _replaced(text, section, index, None)

    def write(old: list[str] | None, indent: int) -> list[str]:
        if old is None:
            return _block(_address(section, index), form, indent)
        return _edited(old, indent, form)

    return _replaced(text, section, index, write)


def _replaced(
    text: str,
    section: str,
    index: int,
    write: Callable[[list[str] | None, int], list[str]] | None,
) -> str:
    """The file with the lines of one control written again, added or, with None, removed.

    Dumping the whole document would move comments about: ruamel keeps the ones that
    precede a block as part of the block before it.
    """
    lines, top, newline = _split(text)
    found = _section(lines, top, section)

    def forget(data: dict) -> None:
        data[section].pop(index, None)

    if found is None:
        if write is None:
            return text
        lines += ["", f"{section}:", *write(None, 2)]
        return _joined(text, lines, newline, forget)

    first, end, value = found
    entries = value.value if isinstance(value, yaml.MappingNode) else []
    if not entries:
        if write is None:
            return text
        lines[first] = re.sub(r":\s*(\{\s*\}|~|null)", ":", lines[first])
        lines[first + 1 : first + 1] = write(None, 2)
        return _joined(text, lines, newline, forget)
    if value.flow_style:
        raise ValueError(_ONE_LINE.format(f"The {section} are"))

    indent = entries[0][0].start_mark.column
    spans = [(_index(name), start, stop) for name, start, stop, _ in _spans(lines, entries, end)]

    span = next(((start, stop) for at, start, stop in spans if at == index), None)
    if span is None:
        if write is None:
            return text
        after = spans[-1][2]
        spaced = len(spans) > 1 and "" in (line.strip() for line in lines[first : spans[-1][1]])
        lines[after:after] = [""] * spaced + write(None, indent)
    else:
        start, stop = span
        lines[start:stop] = [] if write is None else write(lines[start:stop], indent)
    return _joined(text, lines, newline, forget)


# --- moving and copying ---


def _control_block(text: str, section: str, page: str, index: int) -> list[str] | None:
    """The lines of one control as written, without indentation; None if the page has none."""
    found: list[str] | None = None

    def grab(block: str) -> str:
        nonlocal found
        lines, top, _ = _split(block)
        part = _section(lines, top, section)
        if part is None or not isinstance(part[2], yaml.MappingNode) or not part[2].value:
            return block
        _, end, value = part
        if value.flow_style:
            raise ValueError(_ONE_LINE.format(f"The {section} are"))
        indent = value.value[0][0].start_mark.column
        for name, start, stop, _ in _spans(lines, value.value, end):
            if _index(name) == index:
                found = [
                    line[indent:] if not line[:indent].strip() else line.lstrip()
                    for line in lines[start:stop]
                ]
        return block

    if page == HOME:
        grab(text)
    else:
        _within_page(text, page, grab, lambda data: None, adds=False)
    return found


def _put(text: str, section: str, page: str, index: int, block: list[str] | None) -> str:
    """The file with a block taken from elsewhere in one place, or with that place empty."""

    def write(old: list[str] | None, indent: int) -> list[str]:
        rest = block[0].split(":", 1)[1]
        moved = [f"{_address(section, index)}:{rest}", *block[1:]]
        return [" " * indent + line if line else line for line in moved]

    change = functools.partial(
        _replaced, section=section, index=index, write=None if block is None else write
    )
    if page == HOME:
        return change(text)

    def forget(data: dict) -> None:
        data["pages"][page][section].pop(index, None)

    return _within_page(text, page, change, forget, adds=block is not None)


class Clip(NamedTuple):
    """A control that was copied, as it was written then."""

    section: str
    lines: tuple[str, ...]
    binding: KeyBinding


def _bindings(config: BridgeConfig, section: str, page: str) -> dict[int, KeyBinding]:
    """What a page itself sets, without what it follows from the first page."""
    return getattr(config if page == HOME else config.pages[page], section)


def _duplicated(text: str, name: str, new: str, title: str, config: BridgeConfig) -> str:
    """The text with a copy of a page after it."""
    if name == HOME:
        dot = config.home_dot
        dot = None if dot is None else list(dot) or False
        text = _with_new_page(text, new, PageForm(title, icon=config.home_icon, dot=dot))
        for index in sorted(config.keys):
            if block := _control_block(text, "keys", HOME, index):
                text = _put(text, "keys", new, index, block)
        others = [page for page in config.pages if page != new]
        return _reordered(text, new, others[0]) if others else text
    lines, top, newline = _split(text)
    _, spans = _pages(lines, top)
    _, start, stop, _ = _page_span(spans, name)
    indent = _depth(lines[start])
    copy = lines[start:stop]
    copy[0] = " " * indent + f"{new}:" + copy[0].split(":", 1)[1]
    if len(copy) == 1:
        copy[0] = _open(copy[0])
    copy = _edited(copy, indent, PageForm(title, config.pages[name].sub))
    lines[stop:stop] = ["", *copy]
    return _joined(text, lines, newline, lambda data: data["pages"].pop(new, None))


def _reordered(text: str, name: str, before: str | None) -> str:
    """The text with a page put before another one, or after all of them."""
    lines, top, newline = _split(text)
    first, spans = _pages(lines, top)
    for wanted_here in (name, before):
        if wanted_here is not None:
            _page_span(spans, wanted_here)
    movable = [span for span in spans if span[0] != HOME]
    names = [span[0] for span in movable]
    wanted = [other for other in names if other != name]
    wanted.insert(len(wanted) if before is None else wanted.index(before), name)
    if wanted == names:
        return text
    places, chunks = [], {}
    for page, start, stop, _ in movable:
        indent = _depth(lines[start])
        while start - 1 > first and (above := lines[start - 1]).lstrip().startswith("#"):
            if _depth(above) > indent:
                break  # it ends the page before
            start -= 1  # a comment stays with the page it introduces
        places.append((start, stop))
        chunks[page] = lines[start:stop]
    changed = lines[: places[0][0]]
    for number, page in enumerate(wanted):
        changed += chunks[page]
        if number + 1 < len(places):
            changed += lines[places[number][1] : places[number + 1][0]]
    changed += lines[places[-1][1] :]
    return _joined(text, changed, newline, lambda data: None)


def _spans(lines: list[str], entries: list, end: int) -> list[tuple]:
    """(name, first line, line after the last, value node) of each entry of a mapping."""
    spans = []
    for number, (key, value) in enumerate(entries):
        start = key.start_mark.line
        stop = entries[number + 1][0].start_mark.line if number + 1 < len(entries) else end
        while stop > start + 1 and _belongs_to_what_follows(lines[stop - 1], key.start_mark.column):
            stop -= 1
        spans.append((key.value, start, stop, value))
    return spans


# --- pages ---


def _depth(line: str) -> int:
    return len(line) - len(line.lstrip())


def _pages(lines: list[str], top: list) -> tuple[int | None, list[tuple]]:
    """The line of the pages setting, and the span of each page."""
    found = _section(lines, top, "pages")
    if found is None:
        return None, []
    first, end, value = found
    entries = value.value if isinstance(value, yaml.MappingNode) else []
    if entries and value.flow_style:
        raise ValueError(_ONE_LINE.format("The pages are"))
    if not entries:
        lines[first] = _open(lines[first])
    return first, _spans(lines, entries, end)


def _open(line: str) -> str:
    """A setting left blank, ready to get lines below it."""
    return re.sub(r":\s*(\{\s*\}|~|null)", ":", line)


def _page_span(spans: list[tuple], name: str) -> tuple:
    for span in spans:
        if span[0] == name:
            return span
    raise ValueError(_BY_HAND)  # the page is there, but not written where it could be edited


def _in_page(
    text: str, name: str, section: str, index: int, form: KeyForm | DialForm | None
) -> str:
    """Like _rewritten, for a control of a further page."""

    def forget(data: dict) -> None:
        data["pages"][name][section].pop(index, None)

    change = functools.partial(_rewritten, section=section, index=index, form=form)
    return _within_page(text, name, change, forget, adds=form is not None)


def _within_page(
    text: str,
    name: str,
    change: Callable[[str], str],
    forget: Callable[[dict], None],
    adds: bool,
) -> str:
    """Edit the block of a further page on its own, as if it were a file."""
    lines, top, newline = _split(text)
    _, spans = _pages(lines, top)
    _, start, stop, value = _page_span(spans, name)
    indent = _depth(lines[start])
    if not (isinstance(value, yaml.MappingNode) and value.value):
        if not adds:
            return text
        lines[start] = _open(lines[start])
    elif value.flow_style:
        raise ValueError(_ONE_LINE.format("This page is"))
    body = lines[start + 1 : stop]
    depths = (_depth(line) for line in body if line.strip()[:1] not in "#")
    inner = next((depth for depth in depths if depth > indent), indent + (indent or 2))
    alone, as_written = [], {}
    for line in body:
        if line[:inner].strip():  # a comment further left than the settings
            alone.append(line.lstrip())
            as_written[line.lstrip()] = line
        else:
            alone.append(line[inner:])
    block = "".join(f"{line}\n" for line in alone)
    try:
        changed = change(block)
    except yaml.YAMLError:
        raise ValueError(_BY_HAND) from None  # it refers to something outside the page
    if changed == block:
        return text
    written = changed.rstrip("\n").split("\n")
    while written and not written[0]:
        del written[0]
    lines[start + 1 : stop] = [
        as_written.get(line, " " * inner + line if line else line) for line in written
    ]
    return _joined(text, lines, newline, forget)


# --- the wide window ---


def _set_setting(
    text: str, name: str, update: Callable[[object], object] | None, before: str = ""
) -> str:
    """The text with one of its settings rewritten, added or, with None, removed."""
    lines, top, newline = _split(text)
    found = _section(lines, top, name)
    if found is None:
        if update is None:
            return text
        block = _redone([f"{name}:"], 0, update)
        later = _section(lines, top, before) if before else None
        if later:
            at = later[0]
            while at and lines[at - 1].startswith("#"):
                at -= 1  # a comment stays with the setting it introduces
            lines[at:at] = [*block, ""]
        elif before and lines:  # a section of the file: set apart
            lines += ["", *block]
        else:
            lines += block
    else:
        first, stop, _ = found
        while stop > first + 1 and _belongs_to_what_follows(lines[stop - 1], 0):
            stop -= 1
        if update is None:
            del lines[first:stop]
            if first and not lines[first - 1] and (first == len(lines) or not lines[first]):
                del lines[first - 1]
        else:
            written = _redone(lines[first:stop], 0, update)
            if written == lines[first:stop]:
                return text
            lines[first:stop] = written
    return newline.join(lines) + newline


def _with_window(text: str, form: WindowForm) -> str:
    def update(old: object) -> object:
        section = old if isinstance(old, CommentedMap) else CommentedMap()
        form.apply(section)
        return section

    changed = _set_setting(text, "window", update, before="pages")
    if changed != text:
        _check_untouched(text, changed, lambda data: data.pop("window", None))
    return changed


def _view_update(form: ValuesForm) -> Callable[[object], object] | None:
    return (lambda old: form.window) if form.window else None


def _with_home_window(text: str, form: ValuesForm) -> str:
    """The first page keeps its values at the top of the file, its view under pages."""
    config = yaml.load(text, Loader=_ConfigLoader) or {}
    if form.style is not None:
        style = "" if form.style == STYLES[0] else form.style
        if style != (config.get("values_style") or ""):
            update = (lambda old: style) if style else None
            changed = _set_setting(text, "values_style", update, before="pages")
            _check_untouched(text, changed, lambda data: data.pop("values_style", None))
            text = changed
    if form.values is not None and (form.values or None) != (config.get("values") or None):
        changed = _set_setting(text, "values", form.listed if form.values else None, before="pages")
        if changed != text:
            _check_untouched(text, changed, lambda data: data.pop("values", None))
        text = changed
    home = (config.get("pages") or {}).get(HOME)
    if form.window == ((home or {}).get("window") or ""):
        return text

    def forget(data: dict) -> None:
        page = data["pages"].pop(HOME, {})
        page.pop("window", None)
        if any(page.values()):
            data["pages"][HOME] = page

    if home is None and HOME not in (config.get("pages") or {}):
        lines, top, newline = _split(text)
        first, spans = _pages(lines, top)
        indent = _depth(lines[spans[0][1]]) if spans else 2
        block = [" " * indent + f"{HOME}:", " " * indent * 2 + f"window: {form.window}"]
        if first is None:
            lines += ["", "pages:", *block]
        else:
            lines[first + 1 : first + 1] = [*block, *([""] if spans else [])]
        return _joined(text, lines, newline, forget)
    if not form.window and set(home) == {"window"}:
        return _without_page(text, HOME)
    change = functools.partial(_set_setting, name="window", update=_view_update(form))
    return _within_page(text, HOME, change, forget, adds=bool(form.window))


def _with_page_window(text: str, name: str, form: ValuesForm) -> str:
    page = ((yaml.load(text, Loader=_ConfigLoader) or {}).get("pages") or {}).get(name) or {}
    if form.window != (page.get("window") or ""):

        def forget_view(data: dict) -> None:
            data["pages"][name].pop("window", None)

        change = functools.partial(_set_setting, name="window", update=_view_update(form))
        text = _within_page(text, name, change, forget_view, adds=bool(form.window))
    if form.style is not None and form.style != (page.get("values_style") or ""):

        def forget_style(data: dict) -> None:
            data["pages"][name].pop("values_style", None)

        update = (lambda old: form.style) if form.style else None
        change = functools.partial(_set_setting, name="values_style", update=update)
        text = _within_page(text, name, change, forget_style, adds=bool(form.style))
    own = page.get("values") if "values" in page else None
    wanted = form.values
    if (wanted is None) != ("values" not in page) or (wanted is not None and wanted != (own or [])):

        def forget_values(data: dict) -> None:
            data["pages"][name].pop("values", None)

        update = None if wanted is None else form.listed
        change = functools.partial(_set_setting, name="values", update=update)
        text = _within_page(text, name, change, forget_values, adds=wanted is not None)
    return text


def _with_new_page(text: str, name: str, form: PageForm) -> str:
    lines, top, newline = _split(text)
    first, spans = _pages(lines, top)
    if first is None:
        lines += ["", "pages:", *_block(name, form, indent=2)]
    elif not spans:
        lines[first + 1 : first + 1] = _block(name, form, indent=2)
    else:
        after = spans[-1][2]
        lines[after:after] = ["", *_block(name, form, _depth(lines[spans[-1][1]]))]
    return _joined(text, lines, newline, lambda data: data["pages"].pop(name, None))


def _with_page_settings(text: str, name: str, form: PageForm) -> str:
    lines, top, newline = _split(text)
    first, spans = _pages(lines, top)

    def forget(data: dict) -> None:
        page = data["pages"].pop(name, None) or {}
        for setting in ("title", "sub", "icon", "dot"):
            page.pop(setting, None)
        if any(page.values()):
            data["pages"][name] = page

    span = next((span for span in spans if span[0] == name), None)
    if span is None:  # only the first page may be missing from the file
        if name != HOME:
            raise ValueError(_BY_HAND)
        if first is None:
            lines += ["", "pages:", *_block(name, form, indent=2)]
        else:
            indent = _depth(lines[spans[0][1]]) if spans else 2
            lines[first + 1 : first + 1] = _block(name, form, indent)
        return _joined(text, lines, newline, forget)
    _, start, stop, value = span
    if name == HOME and isinstance(value, yaml.MappingNode):
        if form.leaves_nothing({key.value for key, _ in value.value}):
            return _without_page(text, name)
    if not (isinstance(value, yaml.MappingNode) and value.value):
        lines[start] = _open(lines[start])
    lines[start:stop] = _edited(lines[start:stop], _depth(lines[start]), form)
    return _joined(text, lines, newline, forget)


def _without_page(text: str, name: str) -> str:
    lines, top, newline = _split(text)
    first, spans = _pages(lines, top)
    _, start, stop, _ = _page_span(spans, name)
    if len(spans) == 1:
        start = first
    del lines[start:stop]
    if len(spans) > 1 and name == spans[0][0] and start < len(lines) and not lines[start]:
        del lines[start]  # the blank line that set it apart from the next page
    if start and not lines[start - 1] and (start == len(lines) or not lines[start]):
        del lines[start - 1]
    return _joined(text, lines, newline, lambda data: data["pages"].pop(name, None))


def _page_name(title: str, config: BridgeConfig) -> str:
    """The name a new page goes by in the file, made from its title."""
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    stem = re.sub(r"[^a-z0-9_]+", "-", plain).strip("-")[:27] or "page"
    if not isinstance(yaml.safe_load(stem), str):  # yes, 123 and the like are not names
        stem = f"page-{stem}"[:27]
    name, number = stem, 1
    while name in (HOME, *MOVES, *config.pages):
        number += 1
        name = f"{stem}-{number}"
    return name


def _opener(config: BridgeConfig, name: str) -> str | None:
    """A key or button that shows the page, in words."""
    for page, place in [(HOME, config), *config.pages.items()]:
        if page == name:
            continue
        for section, kind in (("keys", "Key"), ("buttons", "Button")):
            for index, binding in getattr(place, section).items():
                if binding.page == name:
                    return f"{kind} {index + 1} on page {config.title(page)}"
    return None


def _belongs_to_what_follows(line: str, indent: int) -> bool:
    content = line.lstrip()
    return not content or (content.startswith("#") and len(line) - len(content) <= indent)


def _address(section: str, index: int) -> str:
    if section != "keys":
        return str(index)
    row, column = divmod(index, KEY_COLS)
    return f"{row}_{column}"


def _block(address: str, form, indent: int) -> list[str]:
    return _edited([" " * indent + address + ":"], indent, form)


def _edited(block: list[str], indent: int, form) -> list[str]:
    """The lines of one block, with the form applied."""

    def apply(old: object) -> object:
        section = CommentedMap() if old is None else old
        form.apply(section)
        return section

    return _redone(block, indent, apply)


def _redone(block: list[str], indent: int, update: Callable[[object], object]) -> list[str]:
    """The lines of one setting, written again with a new value."""
    alone = [line.lstrip() if line[:indent].strip() else line[indent:] for line in block]
    inner = (len(line) - len(line.lstrip()) for line in alone[1:] if line.strip()[:1] not in "#")
    editor = _editor(next((depth for depth in inner if depth), 2))
    try:
        document = editor.load("\n".join(alone) + "\n")
    except YAMLError:
        raise ValueError(_BY_HAND) from None
    address = next(iter(document))
    value = update(document[address])
    if value is not document[address]:
        document[address] = value
    output = io.StringIO()
    editor.dump(document, output)
    return [
        " " * indent + line if line else line for line in output.getvalue().rstrip().split("\n")
    ]


def _index(written: object) -> int:
    try:
        return BridgeConfig._parse_key_index(written)
    except ValueError:
        return -1


def _check_untouched(before: str, after: str, forget: Callable[[dict], None]) -> None:
    """Everything but what was edited must read the same: shared YAML blocks could say otherwise."""

    def numbered(place: dict) -> dict:
        for name in _COUNTS:
            place[name] = {_index(key): value for key, value in (place.get(name) or {}).items()}
        return place

    def rest(text: str) -> dict:
        data = numbered(dict(yaml.load(text, Loader=_ConfigLoader) or {}))
        pages = data.get("pages") or {}
        data["pages"] = {name: numbered(dict(page or {})) for name, page in pages.items()}
        forget(data)
        return data

    try:
        same = rest(before) == rest(after)
    except (yaml.YAMLError, ValueError, KeyError, TypeError, AttributeError):
        same = False
    if not same:
        raise ValueError(_BY_HAND)
