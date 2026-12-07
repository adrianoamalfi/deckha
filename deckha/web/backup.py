"""keys.yaml as a file to keep elsewhere: everything but the way to Home Assistant."""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

import yaml

from deckha.bridge.config import _ConfigLoader

LIMIT = 256 * 1024  # far more than any setup needs
_MOST = 100_000  # settings and values, counting a shared block each time it is used
_CONNECTION = "home_assistant"
# A Home Assistant token, whole or in part, wherever it was left.
_TOKEN = re.compile(r"eyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+){0,2}")
_BY_HAND = "The Home Assistant settings cannot be told apart from the rest: copy the file by hand"
_NO_SETUP = "This file holds no DeckHA setup"
_ENDLESS = "The file refers to itself or holds too many things to be a DeckHA setup"


def export(text: str) -> str:
    """The file as written, without its connection settings or any trace of them."""
    lines, newline = _lines(text)
    kept, removed, _ = _without_connection(lines)
    cleaned = newline.join(_without_alarm_codes(kept)) + newline
    for secret in _secrets(newline.join(removed)):
        cleaned = secret.sub("***", cleaned)
    return _TOKEN.sub("***", cleaned)


def merge(chosen: bytes, current: bytes) -> bytes:
    """A chosen backup with the connection settings of the current file."""
    if len(chosen) > LIMIT:
        raise ValueError("The file is too large to be a DeckHA setup")
    try:
        text = chosen.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("This is not a text file") from None
    if "\0" in text:
        raise ValueError("This is not a text file")
    lines, newline = _lines(text)
    kept, _, place = _without_connection(lines)
    kept = _without_alarm_codes(kept)
    if not _data(kept):
        raise ValueError(_NO_SETUP)
    try:
        own = _without_connection(_lines(current.decode("utf-8-sig"))[0])[1]
    except ValueError:
        raise ValueError("keys.yaml is wrong now: fix it by hand first") from None
    kept[place:place] = own
    return (newline.join(kept) + newline).encode("utf-8")


def _lines(text: str) -> tuple[list[str], str]:
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.removeprefix("﻿").replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines, newline


def _without_alarm_codes(lines: list[str]) -> list[str]:
    """Keep normal backups verbatim and remove inline codes from older configurations."""
    data = _data(lines)
    seen: set[int] = set()

    def remove(value: object) -> bool:
        if not isinstance(value, (dict, list)) or id(value) in seen:
            return False
        seen.add(id(value))
        removed = False
        children: Iterable[object]
        if isinstance(value, dict):
            entity = value.get("entity")
            if isinstance(entity, str) and entity.startswith("alarm_control_panel."):
                removed = "code" in value
                value.pop("code", None)
            children = value.values()
        else:
            children = value
        for child in children:
            removed = remove(child) or removed
        return removed

    return yaml.safe_dump(data, sort_keys=False).splitlines() if remove(data) else lines


def _data(lines: list[str]) -> dict:
    try:
        data = yaml.load("\n".join(lines), Loader=_ConfigLoader)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark else ""
        raise ValueError(f"The file is not valid YAML{where}") from None
    except RecursionError:
        raise ValueError(_ENDLESS) from None
    size(data, {}, set())
    if data is not None and not isinstance(data, dict):
        raise ValueError(_NO_SETUP)
    return data or {}


def size(value: object, known: dict[int, int], above: set[int]) -> int:
    """How much a value stands for. Anchors let a few lines stand for no end of things."""
    if not isinstance(value, (dict, list)):
        return 1
    place = id(value)
    if place in above:
        raise ValueError(_ENDLESS)
    if place not in known:
        above.add(place)
        inside = value.values() if isinstance(value, dict) else value
        known[place] = 1 + sum(size(one, known, above) for one in inside)
        above.discard(place)
        if known[place] > _MOST:
            raise ValueError(_ENDLESS)
    return known[place]


def _without_connection(lines: list[str]) -> tuple[list[str], list[str], int]:
    """The other lines, the lines of the connection settings, and where those were."""
    wanted = {name: value for name, value in _data(lines).items() if name != _CONNECTION}
    root = yaml.compose("\n".join(lines), Loader=_ConfigLoader)
    top = root.value if root else []
    starts = [name.start_mark.line for name, _ in top]
    kept: list[str] = []
    removed: list[str] = []
    place = None
    done = 0
    for position, (name, _) in enumerate(top):
        if name.value != _CONNECTION:
            continue
        first = starts[position]
        stop = starts[position + 1] if position + 1 < len(top) else len(lines)
        # Blank lines and comments before the next setting are about that one.
        while stop > first + 1 and (not lines[stop - 1] or lines[stop - 1].startswith("#")):
            stop -= 1
        kept += lines[done:first]
        place = len(kept) if place is None else place
        removed += lines[first:stop]
        done = stop
    kept += lines[done:]
    if _data(kept) != wanted:
        raise ValueError(_BY_HAND)
    if place is None:
        first = starts[0] if starts else len(kept)
        place = min(first, len(kept))
    return kept, removed, place


def _secrets(section: str) -> list[re.Pattern]:
    """What the removed settings said, to be found again anywhere else in the file."""
    values = (yaml.load(section, Loader=_ConfigLoader) or {}).get(_CONNECTION) if section else None
    if not isinstance(values, dict):
        return []
    url, token = str(values.get("url") or ""), str(values.get("token") or "")
    found = [re.compile(re.escape(value)) for value in (token, url.rstrip("/")) if len(value) > 3]
    host = urlsplit(url).hostname or ""
    if "." in host or ":" in host:  # a bare word could be part of an entity id
        found.append(re.compile(rf"(?<![\w.-]){re.escape(host)}(?![\w-])"))
    return found
