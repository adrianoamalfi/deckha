"""What an action does by default, how it is confirmed and when it is refused."""

from __future__ import annotations

# Services used when the config names only an entity.
DEFAULT_SERVICES = {
    "scene": "turn_on",
    "script": "turn_on",
    "button": "press",
    "input_button": "press",
    "automation": "trigger",
    "media_player": "media_play_pause",
    "lock": "lock",
    "vacuum": "start",
}

# Domains whose state is worth showing on the key.
STATEFUL_DOMAINS = frozenset(
    {
        "automation", "binary_sensor", "climate", "cover", "fan", "group", "humidifier",
        "input_boolean", "light", "lock", "media_player", "remote", "siren", "switch",
        "vacuum", "valve",
    }
)  # fmt: skip

# Domains whose integrations may report the effect of an accepted command very late (Spotify
# takes up to half a minute): for these, acceptance by Home Assistant counts as success.
SLOW_REPORTING = frozenset({"media_player"})

# Commands that say nothing about the entity's state: their keys look like commands.
# service -> (label, icon) used unless the key has its own.
COMMANDS = {
    "media_next_track": ("Next", "mdi:skip-next"),
    "media_previous_track": ("Previous", "mdi:skip-previous"),
    "media_stop": ("Stop", "mdi:stop"),
    "volume_up": ("Volume +", "mdi:volume-plus"),
    "volume_down": ("Volume -", "mdi:volume-minus"),
}

# What the editor offers for a key, by kind of entity: (service, what it does).
# An empty service is the kind's usual one.
_ON_OFF = (("", "Switch on or off"), ("turn_on", "Switch on"), ("turn_off", "Switch off"))
CHOICES = {
    "light": _ON_OFF,
    "switch": _ON_OFF,
    "input_boolean": _ON_OFF,
    "fan": _ON_OFF,
    "climate": _ON_OFF,
    "media_player": (
        ("", "Play or pause"),
        ("media_next_track", "Next track"),
        ("media_previous_track", "Previous track"),
        ("volume_up", "Volume up"),
        ("volume_down", "Volume down"),
        ("media_stop", "Stop"),
    ),
    "cover": (
        ("", "Open or close"),
        ("open_cover", "Open"),
        ("close_cover", "Close"),
        ("stop_cover", "Stop"),
    ),
}

_OFF_STATES = frozenset(
    {"off", "closed", "closing", "locked", "locking", "idle", "paused", "standby", "docked",
     "not_home"}
)  # fmt: skip

_OPENINGS = frozenset({"garage", "gate", "door"})


def domain_of(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def default_service(domain: str) -> str:
    return DEFAULT_SERVICES.get(domain, "toggle")


def is_on(state: str) -> bool:
    return state not in _OFF_STATES


def risk(domain: str, service: str, state: dict) -> str | None:
    """Why this action must not run on a single press, or None if it may."""
    if domain == "alarm_control_panel":
        return "alarm panels"
    if domain == "lock" and service != "lock":
        return "unlocking"
    if domain == "valve" and not service.startswith("close"):
        return "opening a valve"
    if (
        domain == "cover"
        and state.get("attributes", {}).get("device_class") in _OPENINGS
        and service not in ("close_cover", "stop_cover")
    ):
        return "opening a garage, gate or door"
    return None


def is_confirmed(
    domain: str,
    service: str,
    state: str,
    changed: bool,
    attributes: dict | None = None,
    data: dict | None = None,
) -> bool:
    """Whether Home Assistant's state shows that an accepted command took effect."""
    if domain not in STATEFUL_DOMAINS:
        return True
    if service in ("toggle", "media_play_pause"):
        return changed
    if service == "turn_on":
        return state != "off"
    if service == "turn_off":
        return state == "off"
    # An opening is only confirmed by saying so: any other change is not it.
    openings = {
        ("lock", "unlock"): ("unlocked", "unlocking"),
        ("lock", "open"): ("open", "opening"),
        ("valve", "open_valve"): ("open", "opening"),
    }
    if (domain, service) in openings:
        unlatched = service == "open" and state == "unlocked" and changed
        return unlatched or state in openings[domain, service]
    if service in ("set_cover_position", "set_valve_position"):
        return changed or (attributes or {}).get("current_position") == (data or {}).get("position")
    targets = {
        "open_cover": ("open", "opening"),
        "close_cover": ("closed", "closing"),
        "lock": ("locked", "locking"),
    }
    return changed or state in targets[service] if service in targets else True
