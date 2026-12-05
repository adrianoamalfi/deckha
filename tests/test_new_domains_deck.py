"""Fans, numbers and colour temperature on the deck and in the editor, with a made-up HA."""

import asyncio

import pytest
from ruamel.yaml import YAML

from conftest import wait_until
from deckha.bridge.config import BridgeConfig
from test_pages import Deck, configured
from test_web import site  # noqa: F401 (fixture)

BODY = """
keys:
  0: {tap: {entity: light.desk}}
  1: {tap: {entity: number.pump}}
  2: {tap: {entity: light.desk}, style: gauge, adjust: color_temp}
dials:
  0: {entity: fan.room}
  1: {entity: number.pump}
  2: {entity: light.desk, adjust: color_temp}
"""


def populate(ha) -> None:
    for entity_id, state, attributes in (
        ("fan.room", "on", {"supported_features": 1, "percentage": 50, "percentage_step": 25}),
        ("number.pump", "45", {"min": 0, "max": 100, "step": 5, "unit_of_measurement": "min"}),
        ("input_number.level", "3", {"min": 0, "max": 10, "step": 1}),
    ):
        ha.states[entity_id] = {"entity_id": entity_id, "state": state, "attributes": attributes}


def lamp(ha) -> None:
    ha.states["light.desk"].update(
        state="on",
        attributes={
            "supported_color_modes": ["color_temp"],
            "brightness": 128,
            "color_temp_kelvin": 3000,
            "min_color_temp_kelvin": 2200,
            "max_color_temp_kelvin": 6500,
        },
    )


class Wired(Deck):
    """Deck from test_pages, with the new kinds of entity in a lamp that is on."""

    def __init__(self, tmp_path, ha, body=BODY, **timing):
        populate(ha)
        super().__init__(tmp_path, ha, body, knob_interval=0.01, **timing)
        lamp(ha)

    async def __aenter__(self):
        await self.bridge.start()
        await wait_until(lambda: self.bridge.views.get(0) == "on")
        return self


@pytest.mark.parametrize(
    ("dial", "call"),
    [
        (0, ("fan", "set_percentage", {"entity_id": "fan.room", "percentage": 75})),
        (1, ("number", "set_value", {"entity_id": "number.pump", "value": 50})),
        (2, ("light", "turn_on", {"entity_id": "light.desk", "color_temp_kelvin": 3100})),
    ],
)
async def test_turning_sends_the_new_level(tmp_path, fake_ha, dial, call):
    async with Wired(tmp_path, fake_ha) as d:
        d.deck.rotate_dial(dial, 1)
        await wait_until(lambda: fake_ha.calls)
        assert fake_ha.calls == [call]


async def test_pressing_a_number_does_nothing_and_says_so(tmp_path, fake_ha, caplog):
    async with Wired(tmp_path, fake_ha) as d:
        with caplog.at_level("INFO", logger="deckha.bridge.core"):
            d.deck.press_key(1)
            d.deck.press_dial(1)
            await wait_until(lambda: d.bridge.inputs == 2)
            await asyncio.sleep(0.05)
        said = [record.getMessage() for record in caplog.records]
        assert "Ignored key 1: a number only shows its value" in said
        assert "Ignored press of knob 1: a number only shows its value" in said
        assert not fake_ha.calls and d.bridge.views[1] != "error"


async def test_instrument_keys_show_the_number_and_the_temperature(tmp_path, fake_ha):
    async with Wired(tmp_path, fake_ha) as d:
        keys = d.bridge.config.keys
        number = d.bridge._look(1, keys[1])
        assert number.gauge == ("45 min", 0.45, True) and number.view == "on"
        colour = d.bridge._look(2, keys[2])
        assert colour.gauge[0] == "3000 K" and colour.icon == "mdi:temperature-kelvin"


async def test_the_window_shows_the_temperature_while_turning(tmp_path, fake_ha):
    fake_ha.apply_services = False
    async with Wired(tmp_path, fake_ha, confirm_timeout=2) as d:
        d.deck.rotate_dial(2, 1)
        await wait_until(lambda: getattr(d.bridge.panel, "value", "") == "3100 K")
        assert d.bridge.panel.status == "pending"


async def test_a_lamp_that_is_off_is_not_switched_on_by_its_temperature(tmp_path, fake_ha, caplog):
    async with Wired(tmp_path, fake_ha) as d:
        await fake_ha.change("light.desk", "off")
        await wait_until(lambda: d.bridge.views.get(0) == "off")
        with caplog.at_level("WARNING", logger="deckha.bridge.core"):
            d.deck.rotate_dial(2, 1)
            await wait_until(lambda: "has no level to adjust" in caplog.text)
        assert not fake_ha.calls


@pytest.mark.parametrize(
    "body",
    [
        "keys:\n  0: {tap: {entity: light.desk}, adjust: color_temp}\n",  # not a gauge
        "dials:\n  0: {entity: fan.room, adjust: color_temp}\n",  # not a light
        "dials:\n  0: {entity: light.desk, adjust: warmth}\n",
    ],
)
def test_adjust_is_checked_when_the_file_is_read(tmp_path, fake_ha, body):
    with pytest.raises(ValueError, match="adjust"):
        configured(tmp_path, fake_ha, body)


def test_both_forms_of_a_knob_take_adjust(tmp_path, fake_ha):
    body = "dials:\n  0: {rotate: {entity: light.desk, adjust: color_temp}}\n"
    config: BridgeConfig = configured(tmp_path, fake_ha, body)
    assert config.dials[0].rotate["adjust"] == "color_temp"


async def test_the_editor_offers_and_saves_the_new_kinds(fake_ha, site):  # noqa: F811
    populate(fake_ha)
    lamp(fake_ha)
    fake_ha.states["light.desk"]["state"] = "off"
    async with site as s:
        await s.sign_in()
        await wait_until(lambda: s.bridge.ha.get_state("input_number.level"))
        async with s.http.get("/api/entities") as reply:
            found = {e["id"]: e for e in await reply.json()}
        assert {"fan.room", "number.pump", "input_number.level"} <= set(found)
        assert found["light.desk"]["colorTemp"] and not found["fan.room"]["colorTemp"]

        async def put(url, **body):
            body["version"] = (await s.deck_view())["version"]
            async with s.http.put(url, json=body) as reply:
                assert reply.status == 200, await reply.text()
            return YAML().load(s.path.read_text())

        saved = await put("/api/dials/0", turn="light.desk", adjust="color_temp", press="same")
        assert saved["dials"][0]["adjust"] == "color_temp"
        assert (await s.deck_view())["dials"][0]["binding"]["adjust"] == "color_temp"
        saved = await put("/api/dials/0", turn="light.desk", adjust="color_temp", press="none")
        assert saved["dials"][0]["rotate"]["adjust"] == "color_temp"
        saved = await put("/api/dials/0", turn="fan.room", adjust="", press="same")
        assert "adjust" not in str(saved["dials"][0])
        saved = await put("/api/keys/3", entity="light.desk", style="gauge", adjust="color_temp")
        assert saved["keys"][3]["adjust"] == "color_temp"
        assert (await s.deck_view())["keys"][3]["binding"]["adjust"] == "color_temp"
        saved = await put("/api/keys/3", entity="light.desk", style="", adjust="")
        assert "adjust" not in saved["keys"][3]
