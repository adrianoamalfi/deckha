"""What an action does by default, how it is confirmed and when it is refused."""

from __future__ import annotations

from deckha.bridge import knobs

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
    "alarm_control_panel": "alarm_arm_away",
}

# Domains whose state is worth showing on the key.
STATEFUL_DOMAINS = frozenset(
    {
        "automation", "binary_sensor", "climate", "cover", "fan", "group", "humidifier",
        "input_boolean", "light", "lock", "media_player", "remote", "siren", "switch",
        "alarm_control_panel",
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
    "alarm_control_panel": (
        ("", "Arm away"),
        ("alarm_arm_home", "Arm home"),
        ("alarm_arm_night", "Arm night"),
        ("alarm_arm_vacation", "Arm vacation"),
        ("alarm_arm_custom_bypass", "Arm with bypass"),
        ("alarm_disarm", "Disarm"),
        ("alarm_trigger", "Trigger the alarm"),
    ),
    "cover": (
        ("", "Open or close"),
        ("open_cover", "Open"),
        ("close_cover", "Close"),
        ("stop_cover", "Stop"),
    ),
}

# Media player services and the supported_features bits any of which allows them.
_MEDIA_NEEDS = {
    "media_next_track": 32,
    "media_previous_track": 16,
    "volume_up": 4 | 1024,
    "volume_down": 4 | 1024,
    "media_stop": 4096,
}

# AlarmControlPanelEntityFeature in Home Assistant.
_ALARM_NEEDS = {
    "alarm_arm_home": 1,
    "alarm_arm_away": 2,
    "alarm_arm_night": 4,
    "alarm_trigger": 8,
    "alarm_arm_custom_bypass": 16,
    "alarm_arm_vacation": 32,
}

# A player in these states declares what it can do; at rest it may declare almost nothing.
PLAYER_BUSY = frozenset({"playing", "paused"})


def offered(domain: str, state: dict) -> list[tuple[str, str]]:
    """The choices for a key, without those the entity says it cannot carry out."""
    choices = list(CHOICES.get(domain, ()))
    if domain == "alarm_control_panel":
        default = default_service(domain)
        return [choice for choice in choices if alarm_supports(choice[0] or default, state)]
    features = state.get("attributes", {}).get("supported_features")
    if domain != "media_player" or state.get("state") not in PLAYER_BUSY:
        return choices
    if not isinstance(features, int):
        return choices
    return [c for c in choices if c[0] not in _MEDIA_NEEDS or features & _MEDIA_NEEDS[c[0]]]


def alarm_supports(service: str, state: dict) -> bool:
    features = state.get("attributes", {}).get("supported_features")
    needed = _ALARM_NEEDS.get(service)
    return needed is None or type(features) is not int or bool(features & needed)


_OFF_STATES = frozenset(
    {"off", "closed", "closing", "locked", "locking", "idle", "paused", "standby", "docked",
     "not_home"}
)  # fmt: skip

# Alarm services and the states that show them done; the word for a key is in ALARM_WORDS.
ALARM_ARMED = {
    "alarm_arm_home": ("armed_home",),
    "alarm_arm_away": ("armed_away",),
    "alarm_arm_night": ("armed_night",),
    "alarm_arm_vacation": ("armed_vacation",),
    "alarm_arm_custom_bypass": ("armed_custom_bypass",),
    "alarm_trigger": ("triggered",),
}
ALARM_SERVICES = frozenset(ALARM_ARMED) | {"alarm_disarm"}
ALARM_WORDS = {
    "armed_home": "HOME",
    "armed_away": "AWAY",
    "armed_night": "NIGHT",
    "armed_vacation": "VACATION",
    "armed_custom_bypass": "BYPASS",
    "arming": "ARMING",
    "pending": "PENDING",
    "disarming": "DISARMING",
    "triggered": "ALARM",
    "disarmed": "DISARMED",
}

_OPENINGS = frozenset({"garage", "gate", "door"})


def domain_of(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def only_shows(domain: str, action: dict) -> bool:
    """Whether pressing has nothing to do: a number is set by turning, unless a service is named."""
    return domain in knobs.NUMBERS and not action.get("service")


def default_service(domain: str) -> str:
    return DEFAULT_SERVICES.get(domain, "toggle")


def is_on(state: str, domain: str = "") -> bool:
    return state not in _OFF_STATES and (domain != "alarm_control_panel" or state != "disarmed")


def risk(domain: str, service: str, state: dict) -> str | None:
    """Why this action must not run on a single press, or None if it may."""
    if domain == "alarm_control_panel" and service in ("alarm_disarm", "alarm_trigger"):
        return "disarming or triggering an alarm"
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
    if domain == "alarm_control_panel":
        if service == "alarm_disarm":
            return state == "disarmed"
        return state in ALARM_ARMED.get(service, ())
    targets = {
        "open_cover": ("open", "opening"),
        "close_cover": ("closed", "closing"),
        "lock": ("locked", "locking"),
    }
    return changed or state in targets[service] if service in targets else True


# --- what a key shows of an entity it only reads ---

# device class -> (word when on, word when off) of a binary sensor
_BINARY_WORDS = {
    "door": ("OPEN", "CLOSED"),
    "window": ("OPEN", "CLOSED"),
    "garage_door": ("OPEN", "CLOSED"),
    "opening": ("OPEN", "CLOSED"),
    "motion": ("MOTION", "CLEAR"),
    "moving": ("MOVING", "STILL"),
    "occupancy": ("PRESENT", "CLEAR"),
    "presence": ("HOME", "AWAY"),
    "smoke": ("SMOKE", "CLEAR"),
    "gas": ("GAS", "CLEAR"),
    "carbon_monoxide": ("CO", "CLEAR"),
    "moisture": ("WET", "DRY"),
    "problem": ("PROBLEM", "OK"),
    "safety": ("UNSAFE", "SAFE"),
    "tamper": ("TAMPER", "OK"),
    "battery": ("LOW", "OK"),
    "connectivity": ("ONLINE", "OFFLINE"),
    "lock": ("UNLOCKED", "LOCKED"),
    "plug": ("PLUGGED", "UNPLUGGED"),
    "vibration": ("VIBRATION", "CLEAR"),
    "cold": ("COLD", "NORMAL"),
    "heat": ("HOT", "NORMAL"),
}
_NO_SPACE = frozenset({"%", "°", "°C", "°F"})
PHYSICAL_STATES: dict[str, dict[str, str]] = {
    "lock": {
        "locked": "off",
        "unlocked": "on",
        "open": "on",
        "opening": "neutral",
        "locking": "neutral",
        "unlocking": "neutral",
        "jammed": "error",
    },
    "cover": {"closed": "off", "open": "on", "opening": "neutral", "closing": "neutral"},
    "valve": {"closed": "off", "open": "on", "opening": "neutral", "closing": "neutral"},
}


def _number_text(state: str, unit: str) -> str:
    """A reading as short text: one decimal at most, the unit close to the number."""
    try:
        number = float(state)
    except ValueError:
        return state.replace("_", " ").upper() if not unit else f"{state} {unit}".strip()
    text = f"{number:.1f}".rstrip("0").rstrip(".") if abs(number) < 1000 else f"{number:.0f}"
    if text == "-0":
        text = "0"
    return f"{text}{unit}" if unit in _NO_SPACE or not unit else f"{text} {unit}"


def reading(domain: str, state: dict) -> tuple[str, str | int | None]:
    """The view and the word of a key that shows this entity: ("on" | "off" | "neutral", text)."""
    value = state["state"]
    attributes = state.get("attributes", {})
    if domain == "binary_sensor":
        words = _BINARY_WORDS.get(attributes.get("device_class"), ("ON", "OFF"))
        on = value == "on"
        return ("on" if on else "off"), words[0 if on else 1]
    if domain in ("person", "device_tracker"):
        at_home = value == "home"
        return ("on" if at_home else "off"), "HOME" if at_home else "AWAY"
    if domain in ("sensor", "number", "input_number"):
        return "neutral", _number_text(value, str(attributes.get("unit_of_measurement") or ""))
    if domain == "alarm_control_panel":
        view = "error" if value == "triggered" else ("on" if is_on(value, domain) else "off")
        return view, ALARM_WORDS.get(value, value.replace("_", " ").upper())
    if domain in PHYSICAL_STATES:
        return PHYSICAL_STATES[domain].get(value, "neutral"), value.replace("_", " ").upper()
    if domain in STATEFUL_DOMAINS:
        return ("on" if is_on(value, domain) else "off"), None
    return "neutral", value.replace("_", " ").upper()
