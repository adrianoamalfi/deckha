"""A key that shows one entity and, when pressed, acts on another."""

import asyncio

import pytest

from deckha.bridge import actions
from deckha.bridge.config import BridgeConfig, KeyBinding
from deckha.bridge.core import DeckBridge
from deckha.hid.fake import FakeDeck
from deckha.renderer import icons
from deckha.web.store import KeyForm
from test_bridge import TOKEN
from test_web import Site
from test_web_controls import send

DOOR = "binary_sensor.front_door"


@pytest.mark.parametrize(
    ("domain", "state", "attributes", "expected"),
    [
        ("binary_sensor", "on", {"device_class": "door"}, ("on", "OPEN")),
        ("binary_sensor", "off", {"device_class": "door"}, ("off", "CLOSED")),
        ("binary_sensor", "on", {"device_class": "motion"}, ("on", "MOTION")),
        ("binary_sensor", "off", {"device_class": "moisture"}, ("off", "DRY")),
        ("binary_sensor", "on", {}, ("on", "ON")),
        ("person", "home", {}, ("on", "HOME")),
        ("person", "not_home", {}, ("off", "AWAY")),
        ("sensor", "21.46", {"unit_of_measurement": "°C"}, ("neutral", "21.5°C")),
        ("sensor", "230", {"unit_of_measurement": "W"}, ("neutral", "230 W")),
        ("sensor", "48.0", {"unit_of_measurement": "%"}, ("neutral", "48%")),
        ("sensor", "1234.5", {"unit_of_measurement": "kWh"}, ("neutral", "1234 kWh")),
        ("sensor", "sunny_day", {}, ("neutral", "SUNNY DAY")),
        ("sensor", "text", {"unit_of_measurement": "x"}, ("neutral", "text x")),
        ("input_select", "night_mode", {}, ("neutral", "NIGHT MODE")),
        ("input_boolean", "on", {}, ("on", None)),
        ("switch", "off", {}, ("off", None)),
        ("lock", "locked", {}, ("off", "LOCKED")),
        ("lock", "jammed", {}, ("error", "JAMMED")),
        ("cover", "closing", {}, ("neutral", "CLOSING")),
        ("valve", "opening", {}, ("neutral", "OPENING")),
        ("sensor", "-0.04", {}, ("neutral", "0")),
        ("alarm_control_panel", "armed_night", {}, ("on", "NIGHT")),
        ("alarm_control_panel", "triggered", {}, ("error", "ALARM")),
    ],
)
def test_what_a_key_says_of_an_entity_it_only_reads(domain, state, attributes, expected):
    assert actions.reading(domain, {"state": state, "attributes": attributes}) == expected


def test_icons_follow_what_is_detected_or_measured():
    assert icons.reading_icon("binary_sensor", "door", True) == "mdi:door-open"
    assert icons.reading_icon("binary_sensor", "door", False) == "mdi:door-closed"
    assert icons.reading_icon("sensor", "temperature", True) == "mdi:thermometer"
    assert icons.reading_icon("person", None, True) == "mdi:account"
    assert icons.reading_icon("weird", None, False) == "mdi:eye-off-outline"
    assert icons.has_domain_icons("light") and not icons.has_domain_icons("sensor")


def keys(text: str) -> KeyBinding:
    return BridgeConfig._parse_key("keys.0", {"label": "Door", **text})


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"show": "front door"}, "show: expected an id"),
        ({"show": 3}, "show: expected an id"),
        ({"show": DOOR, "page": "next"}, "either show or page"),
    ],
)
def test_show_must_be_an_entity_and_not_a_page(data, problem):
    with pytest.raises(ValueError, match=problem):
        keys(data)


def test_show_and_tap_are_independent():
    binding = keys({"show": DOOR, "tap": {"entity": "light.desk"}})
    assert binding.show == DOOR and binding.tap == {"entity": "light.desk"}
    assert keys({"show": DOOR}).tap is None


async def test_the_key_shows_the_sensor_and_a_press_acts_on_the_other_entity(fake_ha):
    fake_ha.states[DOOR] = {
        "entity_id": DOOR,
        "state": "on",
        "attributes": {"device_class": "door", "friendly_name": "Front door"},
    }
    binding = keys({"show": DOOR, "tap": {"entity": "light.desk"}})
    only = keys({"show": DOOR})
    config = BridgeConfig(
        ha_url=fake_ha.url, ha_token=TOKEN, brightness=60, keys={0: binding, 1: only}
    )
    bridge = DeckBridge(config, deck=FakeDeck(), confirm_timeout=0.3, retry_initial=0.02)
    await bridge.start()
    try:
        await asyncio.sleep(0.3)
        assert bridge.views[0] == "on" and bridge.views[1] == "on"
        look = bridge._look(0, binding)
        assert (look.domain, look.value, look.icon) == ("binary_sensor", "OPEN", "mdi:door-open")
        bridge.deck.press_key(1)
        bridge.deck.release_key(1)
        await asyncio.sleep(0.2)
        assert fake_ha.calls == []  # a key that only shows does nothing
        bridge.deck.press_key(0)
        bridge.deck.release_key(0)
        await asyncio.sleep(0.3)
        assert fake_ha.calls == [("light", "toggle", {"entity_id": "light.desk"})]
        fake_ha.states[DOOR]["state"] = "off"
        await fake_ha.push(fake_ha.states[DOOR])
        await asyncio.sleep(0.2)
        assert bridge._look(1, only).value == "CLOSED"
    finally:
        await bridge.stop()


async def test_a_missing_or_unavailable_sensor_says_so(fake_ha):
    fake_ha.states["sensor.gone"] = {
        "entity_id": "sensor.gone",
        "state": "unavailable",
        "attributes": {},
    }
    config = BridgeConfig(
        ha_url=fake_ha.url,
        ha_token=TOKEN,
        keys={0: keys({"show": "sensor.gone"}), 1: keys({"show": "sensor.nowhere"})},
    )
    bridge = DeckBridge(config, deck=FakeDeck(), retry_initial=0.02)
    await bridge.start()
    try:
        await asyncio.sleep(0.3)
        assert bridge.views[0] == "unavailable"
        assert bridge.views[1] == "missing"
    finally:
        await bridge.stop()


async def test_the_editor_saves_a_key_that_only_shows_and_one_that_also_acts(fake_ha, tmp_path):
    async with Site(fake_ha, tmp_path / "keys.yaml") as s:
        await s.sign_in()
        view = await s.deck_view()
        status, body = await send(
            s, "PUT", "/api/keys/0", {"version": view["version"], "show": DOOR, "entity": ""}
        )
        assert status == 200, body
        saved = BridgeConfig.load(s.path).keys[0]
        assert saved.show == DOOR and saved.tap is None
        view = await s.deck_view()
        assert view["keys"][0]["binding"]["show"] == DOOR
        status, body = await send(
            s,
            "PUT",
            "/api/keys/0",
            {"version": view["version"], "show": DOOR, "entity": "light.desk", "hold": True},
        )
        assert status == 200, body
        saved = BridgeConfig.load(s.path).keys[0]
        assert saved.show == DOOR and saved.tap["entity"] == "light.desk" and saved.hold
        view = await s.deck_view()
        status, _ = await send(
            s,
            "PUT",
            "/api/keys/0",
            {"version": view["version"], "show": "", "entity": "light.desk"},
        )
        assert status == 200
        assert BridgeConfig.load(s.path).keys[0].show is None
        status, _ = await send(
            s, "PUT", "/api/keys/0", {"version": view["version"], "show": DOOR, "page_to": "next"}
        )
        assert status == 400
        status, _ = await send(s, "PUT", "/api/keys/0", {"version": view["version"], "entity": ""})
        assert status == 400


@pytest.mark.parametrize(
    ("entity", "state", "attributes", "icon"),
    [
        ("sensor.power", "230", {}, "mdi:eye"),
        ("sensor.soil", "40", {"device_class": "moisture"}, "mdi:water-percent"),
        ("sensor.phone", "80", {"device_class": "battery"}, "mdi:battery"),
        ("sun.sun", "above_horizon", {}, "mdi:white-balance-sunny"),
        ("sun.sun", "below_horizon", {}, "mdi:weather-night"),
        (DOOR, "off", {"device_class": "door"}, "mdi:door-closed"),
    ],
)
async def test_a_reading_is_not_drawn_as_switched_off(fake_ha, entity, state, attributes, icon):
    fake_ha.states[entity] = {"entity_id": entity, "state": state, "attributes": attributes}
    key = BridgeConfig._parse_key("keys.0", {"show": entity})
    config = BridgeConfig(ha_url=fake_ha.url, ha_token=TOKEN, brightness=60, keys={0: key})
    bridge = DeckBridge(config, deck=FakeDeck(), retry_initial=0.02)
    await bridge.start()
    try:
        await asyncio.sleep(0.3)
        assert bridge._look(0, key).icon == icon
    finally:
        await bridge.stop()


def test_the_preview_of_a_show_only_key_keeps_the_chosen_parts():
    form = KeyForm(entity="", label="", icon="", style="", hide=["icon"], show=DOOR)
    assert form.preview(None)["hide"] == ["icon"]
