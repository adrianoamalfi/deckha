"""The diagnostics file: how things are, to be attached to a problem report.

Nothing is sent anywhere. The token and the address never enter it; entity ids, names and
free text are replaced where DeckHA can tell them, and the file says to read it before sharing.
"""

from __future__ import annotations

import json
import logging
import platform
import re
import time
from collections import deque
from collections.abc import Iterable
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from deckha import __version__
from deckha.bridge import params
from deckha.bridge.config import ACTIVATE, HOME, MOVES, PARTS, TOKEN_PLACEHOLDER, _ConfigLoader
from deckha.bridge.window import STYLES, VIEWS
from deckha.web.backup import size

LINES = 500  # of the log kept in memory
LINE = 2000  # characters of one of them, a traceback included
_HIDDEN = "(hidden)"
_DOMAINS = (
    "air_quality|alarm_control_panel|assist_satellite|automation|binary_sensor|button|calendar|"
    "camera|climate|conversation|counter|cover|date|datetime|device_tracker|event|fan|group|"
    "humidifier|image|input_boolean|input_button|input_datetime|input_number|input_select|"
    "input_text|lawn_mower|light|lock|media_player|notify|number|person|remote|scene|schedule|"
    "script|select|sensor|siren|sun|switch|text|time|timer|todo|update|vacuum|valve|"
    "water_heater|weather|zone"
)
_ENTITY = re.compile(rf"(?<![\w.])({_DOMAINS})\.([a-z0-9_]+)(?!\w)")
# What follows a domain in the name of a service, or of a source file.
_NOT_AN_ENTITY = re.compile(
    r"(turn_on|turn_off|toggle|press|trigger|start|stop|pause|lock|unlock|open|activate|reload|"
    r"increment|decrement|select_source|py|yaml)|(set|open|close|stop|media|volume|alarm)_\w+"
)
_SECRETS = (
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+){0,2}"), "***"),
    (re.compile(r"\b(https?|wss?)://[^\s'\"/]+"), r"\1://<address>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<address>"),
    (re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{0,4}::|(?:[0-9a-fA-F]{1,4}:){4,})[0-9a-fA-F:]*"),
     "<address>"),
    (re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:local|lan|home\.arpa)\b"), "<address>"),
    (re.compile(r"(/(?:home|Users))/[^/\s'\"]+"), r"\1/user"),
)  # fmt: skip
_SHORTEST_NAME = 3  # shorter ones cannot be told from ordinary words
# Words of the configuration that say nothing about anybody.
_WORDS = {
    HOME, *MOVES, *PARTS, *VIEWS, *STYLES, "gauge", "color_temp", "on", "off", "playing",
    "paused", "idle", "open", "closed", "not_home", *ACTIVATE,
    *(param for kind in params.PARAMETERS.values() for param in kind),
}  # fmt: skip


class LogMemory(logging.Handler):
    """The latest lines of the log, for the diagnostics: the service cannot read the journal."""

    def __init__(self, limit: int = LINES) -> None:
        super().__init__(logging.INFO)
        self.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        self._lines: deque[str] = deque(maxlen=limit)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._lines.append(self.format(record)[:LINE])
        except Exception:  # as every handler: a line that cannot be written is not fatal
            self.handleError(record)

    def lines(self) -> list[str]:
        with self.lock:
            return list(self._lines)


class Masker:
    """Replaces what is personal; the same thing gets the same stand-in all through the file."""

    def __init__(
        self,
        secrets: Iterable[str] = (),
        entities: Iterable[str] = (),
        names: Iterable[str] = (),
        pages: Iterable[str] = (),
    ) -> None:
        self._secrets = sorted((s for s in secrets if len(s) > 3), key=len, reverse=True)
        self._known = set(entities)
        self._entities: dict[str, str] = {}
        self._words: dict[str, str] = {}
        for number, page in enumerate(dict.fromkeys(pages), 1):
            self._words[page] = f"page_{number}"
        number = 0
        for name in dict.fromkeys(names):
            if len(name) >= _SHORTEST_NAME and name not in self._words and name not in _WORDS:
                number += 1
                self._words[name] = f"name_{number}"
        longest = sorted(self._words, key=len, reverse=True)
        self._pattern = (
            re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, longest))})(?!\w|\.entity_)")
            if longest
            else None
        )

    def entity(self, entity_id: str) -> str:
        domain = entity_id.split(".", 1)[0]
        if entity_id not in self._entities:
            self._entities[entity_id] = f"{domain}.entity_{len(self._entities) + 1}"
        return self._entities[entity_id]

    def page(self, name: str) -> str:
        return name if name in (HOME, *MOVES) else self._words.get(name, _HIDDEN)

    def text(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        for pattern, stand_in in _SECRETS:
            text = pattern.sub(stand_in, text)

        def entity(found: re.Match) -> str:
            if found[0] not in self._known and _NOT_AN_ENTITY.fullmatch(found[2]):
                return found[0]
            return self.entity(found[0])

        text = _ENTITY.sub(entity, text)
        if self._pattern:
            text = self._pattern.sub(lambda found: self._words[found[0]], text)
        return text


def setup(raw: dict, mask: Masker) -> str:
    """The configuration without its connection, comments, names and free text."""

    def shown(name: str, value: object) -> object:
        if name in ("data", "code"):  # a code is a secret even when written as a number
            return _HIDDEN
        if name == "pages" and isinstance(value, dict):
            return {mask.page(str(page)): shown("", inside) for page, inside in value.items()}
        if isinstance(value, dict):
            return {key: shown(str(key), inside) for key, inside in value.items()}
        if isinstance(value, list):
            return [shown(name, inside) for inside in value]
        if not isinstance(value, str):
            return value
        if name in ("label", "title"):
            return _HIDDEN
        if name == "page":
            return mask.page(value)
        if name == "icon":
            return value if value.startswith("mdi:") else "(image)"
        if _ENTITY.fullmatch(value):
            return mask.entity(value)
        if value in _WORDS or (name == "service" and re.fullmatch(r"[a-z0-9_.]+", value)):
            return value
        if name == "hours" and re.fullmatch(r"[\d: -]+", value):
            return value
        return _HIDDEN

    kept = {name: value for name, value in raw.items() if name != "home_assistant"}
    return yaml.safe_dump(shown("", kept), sort_keys=False, allow_unicode=True, width=1000)


def deck_facts(said: str | None) -> str:
    """Of what the deck reports about itself, only model and versions: it may say its serial."""
    if said is None:
        return "not received"
    try:
        data = json.loads(said)
        facts = [
            f"{name} {value}"
            for name, value in data.items()
            if re.search(r"version|^fw|devicetype|hardware", name, re.IGNORECASE)
            and not re.search(r"serial|mac|^sn", name, re.IGNORECASE)
        ]
    except (ValueError, AttributeError):
        return "received, not understood"
    return ", ".join(facts) or "no version in it"


def build(bridge, path: Path | str, memory: LogMemory | None, root: Path | str = "/") -> str:
    """The whole file. What cannot be read is said so: it never fails for that."""
    root, path = Path(root), Path(path)
    raw, wrong = {}, None
    try:
        raw = yaml.load(path.read_text("utf-8-sig"), Loader=_ConfigLoader) or {}
        if not isinstance(raw, dict):
            raw, wrong = {}, "it holds no settings"
        size(raw, {}, set())  # a file that refers to itself cannot be written out
    except (OSError, ValueError, yaml.YAMLError, RecursionError) as error:
        raw, wrong = {}, type(error).__name__  # the message could quote the file
    mask = _masker(bridge, raw)
    ha = bridge.ha
    state = "offline" if not ha.online else "starting" if ha.starting else "online"
    commands = {True: "yes", False: "no", None: "unknown"}[ha.commands if ha.online else None]
    last = bridge.last_input
    when = "none" if last is None else f"{(time.monotonic() - last) / 60:.0f} min ago"
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    parts = [
        f"DeckHA diagnostics, {now}",
        "Entity ids, names and free text are replaced where DeckHA can tell them; the token and",
        "the address of Home Assistant are left out. Read this file before sharing it.",
        "",
        "## Versions",
        f"DeckHA {__version__}",
        f"Python {platform.python_version()}",
        f"System: {_system(root)}",
        f"Kernel: {platform.system()} {platform.release()} {platform.machine()}",
        *(f"{name} {_package(name)}" for name in ("aiohttp", "websockets", "Pillow", "hidapi")),
        "",
        "## Machine",
        f"Model: {_read(root / 'proc/device-tree/model')}",
        f"Under-voltage: {_under_voltage(root)}",
        f"Temperature: {_temperature(root)}",
        "",
        "## Now",
        f"Running for: {(time.monotonic() - bridge.started) / 60:.0f} min",
        f"Deck: {'connected' if bridge.deck.connected else 'not connected'}",
        f"Deck says: {deck_facts(bridge.deck_info)}",
        f"Deck reports: {bridge.deck.reports}, inputs: {bridge.inputs}, last input: {when}",
        f"Page shown: {mask.page(bridge.page)}",
        f"Home Assistant: {state}, entities: {len(ha.states())}, takes orders: {commands}",
        f"Waiting for: {bridge.problem or 'nothing'}",
        "",
        "## Setup",
        f"keys.yaml cannot be read now ({wrong})" if wrong else setup(raw, mask).rstrip(),
        "",
        "## Log since the start",
    ]
    lines = memory.lines() if memory else []
    parts += [mask.text(line) for line in lines] or ["not kept"]
    return "\n".join(parts) + "\n"


def _masker(bridge, raw: dict) -> Masker:
    config = bridge.config
    entities, names = [], []
    for state in bridge.ha.states():
        entities.append(state["entity_id"])
        if name := state.get("attributes", {}).get("friendly_name"):
            names.append(str(name))
    pages = list(config.pages)
    seen: set[int] = set()

    def walk(value: object, name: str = "") -> None:
        if isinstance(value, (dict, list)):
            if id(value) in seen:  # a block shared by anchors is looked at once
                return
            seen.add(id(value))
        if isinstance(value, dict):
            if name == "pages":
                pages.extend(map(str, value))
            for key, inside in value.items():
                walk(inside, str(key))
        elif isinstance(value, list):
            for inside in value:
                walk(inside, name)
        elif isinstance(value, str):
            if name in ("label", "title"):
                names.append(value)
            elif _ENTITY.fullmatch(value):
                entities.append(value)

    walk(raw)
    names += [config.home_title or "", *(page.title or "" for page in config.pages.values())]
    token = str(config.ha_token)
    url = str(config.ha_url).rstrip("/")
    secrets = [url, urlsplit(url).hostname or ""]  # errors may name the host alone
    if token != TOKEN_PLACEHOLDER:
        secrets.append(token)
    return Masker(secrets, entities, names, pages)


def _read(path: Path) -> str:
    try:
        return path.read_text("utf-8", "replace").strip("\0\n ") or "not readable"
    except OSError:
        return "not readable"


def _system(root: Path) -> str:
    found = re.search(r'^PRETTY_NAME="?([^"\n]+)', _read(root / "etc/os-release"), re.MULTILINE)
    return found[1] if found else platform.platform()


def _under_voltage(root: Path) -> str:
    for sensor in sorted((root / "sys/class/hwmon").glob("hwmon*")):
        if _read(sensor / "name") == "rpi_volt":
            alarm = _read(sensor / "in0_lcrit_alarm")
            return {"0": "not reported now", "1": "reported"}.get(alarm, "not readable")
    return "not readable"


def _temperature(root: Path) -> str:
    try:
        return f"{int(_read(root / 'sys/class/thermal/thermal_zone0/temp')) / 1000:.1f} °C"
    except ValueError:
        return "not readable"


def _package(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "not found"
